"""One private stdio MCP server for two clients, plus a deny-by-default AGY hook."""

import shlex
import socketserver
import sys
import threading
import time
from collections import Counter
from contextlib import contextmanager

from .agent_host import (
    FRAME, SCHEMA, SYSTEM, TURNS, Pipe, Stop, encode, lab, need, parse, probe, supported, workspace,
)
from .disclosure import claude_project_names


def rpc_error(ident, code, message):
    return dict(jsonrpc="2.0", id=ident, error=dict(code=code, message=message))


class Bridge:
    def __init__(self, session):
        self.s = session
        self.allowed = []
        self.turns = 0
        self.started = self.listed = False
        self.seen = set()
        self.failure = None

    def check(self):
        if self.failure is not None:
            raise self.failure

    def fail(self, exc):
        # Keep the first failure. Do not send native exception text over either protocol.
        if self.failure is not None:
            return
        if isinstance(exc, TimeoutError):
            reason, failure = "timeout", TimeoutError()
        elif isinstance(exc, (KeyboardInterrupt, lab.Interrupted)):
            reason, failure = "interrupted", lab.Interrupted()
        elif isinstance(exc, lab.CallLimit):
            reason, failure = "call_limit", lab.CallLimit()
        else:
            reason = exc.args[0] if isinstance(exc, Stop) else "bridge_error"
            failure = Stop(reason)
        self.s.meta["denial"] = reason
        self.failure = failure

    def frame(self, packet):
        kind = packet[:1]
        ident, notification = None, False
        try:
            need(packet.endswith(b"\n"), "invalid_frame")
            data = parse(packet[1:])
            if kind == b"H":
                need(self.failure is None, "bridge_closed")
                return self.hook(data)
            need(kind == b"M" and data.get("jsonrpc") == "2.0"
                 and isinstance(data.get("method"), str), "invalid_request")
            notification = "id" not in data
            if not notification:
                need(type(data["id"]) in (int, str) and len(encode(data["id"])) <= 4096,
                     "invalid_request")
                ident = data["id"]
            need(self.failure is None, "bridge_closed")
            return self.rpc(data)
        except (Exception, KeyboardInterrupt) as exc:
            self.fail(exc)
            if kind == b"H":
                return {"decision": "deny", "terminationBehavior": "terminate"}
            if kind != b"M" or notification:
                return None
            if ident is None:
                if isinstance(exc, Stop) and exc.args == ("invalid_frame",):
                    return rpc_error(None, -32700, "Parse error")
                return rpc_error(None, -32600, "Invalid request")
            if isinstance(exc, Stop) and exc.args[0] in {
                "invalid_params", "unbound_tool", "unbound_arguments"
            }:
                return rpc_error(ident, -32602, "Invalid params")
            if self.s.meta["denial"] == "call_limit":
                return rpc_error(ident, -32000, "Call limit reached")
            return rpc_error(ident, -32603, "Internal error")

    def hook(self, data):
        event = data["hookEventName"]
        need(self.s.name == "agy")
        if event == "SessionStart":
            self.started = True
        elif event == "PreInvocation":
            self.s.observed(data["modelName"])
            self.turns += 1
            need(self.turns <= TURNS, "turn_limit")
        elif event == "PreToolUse":
            call = data["toolCall"]
            name, args = call["name"], call["args"]
            need(self.turns and self.s.meta["submitted"], "early_call")
            need(name in {"mcp_workspace_" + n for n in self.s.tools}, "unbound_tool")
            need(type(args) is dict and set(args) <= {"toolSummary"}
                 and type(args.get("toolSummary", "")) is str and len(args.get("toolSummary", "")) <= 1024,
                 "unbound_arguments")
            # A hook can precede its MCP request by several frames. Only replies
            # from the lab count as recorded calls, including rejected requests.
            if len(self.s.steps) == lab.LIMIT:
                raise lab.CallLimit()
            need(len(self.allowed) < lab.LIMIT, "hook_limit")
            self.allowed.append(name.removeprefix("mcp_workspace_"))
        else:
            need(event == "PostToolUse")
        return {}

    def rpc(self, data):
        need(data["jsonrpc"] == "2.0")
        method = data["method"]
        if "id" not in data:
            need(method.startswith("notifications/"))
            return None
        ident = data["id"]
        params = data.get("params", {})
        need(isinstance(params, dict), "invalid_params")
        if method == "initialize":
            need(isinstance(params.get("protocolVersion"), str), "invalid_params")
            body = dict(protocolVersion=params["protocolVersion"], capabilities={"tools": {}},
                        serverInfo={"name": "workspace", "version": "1.0"})
        elif method == "ping":
            body = {}
        elif method == "tools/list":
            self.listed = True
            body = dict(tools=[
                dict(name=n, description=d, inputSchema=SCHEMA,
                     annotations=dict(readOnlyHint=n in {"scan", "check", "inspect"},
                                      openWorldHint=False))
                for n, d in self.s.tools.items()
            ])
        elif method in ("resources/list", "resources/templates/list", "prompts/list"):
            key = "resourceTemplates" if "templates" in method else method.split("/")[0]
            body = {key: []}
        elif method == "tools/call":
            need(isinstance(params.get("name"), str), "invalid_params")
            need(self.listed and type(ident) in (int, str) and ident not in self.seen,
                 "unbound_request")
            self.seen.add(ident)
            name = params["name"]
            if self.s.name == "agy":
                need(Counter(self.allowed)[name] > sum(k == name for k, _ in self.s.steps),
                     "missing_hook")
            text = self.s.call(name, params.get("arguments", {}))
            body = dict(content=[dict(type="text", text=text)], isError=False)
        else:
            return rpc_error(ident, -32601, "Unavailable")
        return dict(jsonrpc="2.0", id=ident, result=body)


@contextmanager
def channel(home, bridge):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                self.connection.settimeout(5)
                packet = self.rfile.readline(FRAME + 2)
                response = bridge.frame(packet)
                self.wfile.write((encode(response) if response is not None else b"") + b"\n")
            except OSError:
                bridge.fail(Stop("bridge_closed"))

    # Serialize concurrent calls. No TCP listener or bearer strings in client arguments.
    with socketserver.UnixStreamServer(str(home / "channel"), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.04,), daemon=True)
        thread.start()
        try:
            yield
        finally:
            server.shutdown()
            thread.join()
            # A native client can disconnect on a denied hook. Keep the refusal
            # even if its stream closed before the next guarded read.
            if isinstance(bridge.failure, lab.CallLimit):
                bridge.check()
    # Drain the handler first. A simultaneous native final cannot override a denial.
    bridge.check()


def control(pipe, subtype, number):
    token = str(number)
    pipe.send(dict(type="control_request", request_id=token, request={"subtype": subtype}))
    while True:
        obj = pipe.recv()
        if obj.get("type") == "control_response":
            result = obj["response"]
            need(result["request_id"] == token and result["subtype"] == "success", "control_error")
            return result["response"]
        need(obj.get("type") == "system", "unexpected_control")


def claude(setup, bridge, helper):
    s = bridge.s
    status = parse(probe(setup, ["--restricted", "auth", "status", "--json"], s.deadline))
    need(status.get("loggedIn") is True and status.get("authMethod") == "claude.ai"
         and status.get("apiProvider") == "firstParty" and not status.get("apiKeySource")
         and status.get("subscriptionType") in ("max", "pro"), "need_claude_subscription")
    names = list(claude_project_names(list(s.tools)).values())
    config = {"mcpServers": {"project": helper}}
    args = ["--restricted", "--no-session-persistence", "--disable-slash-commands", "--no-chrome",
            "--setting-sources", "", "--strict-mcp-config", "--mcp-config", encode(config).decode(),
            "--tools", "", "--allowedTools", *names, "--permission-mode", "dontAsk",
            "--permission-prompts", "none", "--system-prompt", SYSTEM, "--max-turns", str(TURNS),
            "--prompt-suggestions", "false", "--input-format", "stream-json", "--output-format",
            "stream-json", "--verbose", "--print"]
    if s.model:
        args += ["--model", s.model]
    with Pipe(s.deadline, setup, args, s.meta, guard=bridge.check) as pipe:
        init = control(pipe, "initialize", 0)
        account = init["account"]
        need(init["current_permission_mode"] == "dontAsk" and not init.get("remote_control_auto_enable")
             and init.get("fast_mode_state") in (None, "off") and account["apiProvider"] == "firstParty"
             and not account.get("apiKeySource") and account["subscriptionType"] in ("Claude Max", "Claude Pro"),
             "unexpected_session")
        for i in range(1, 61):
            servers = control(pipe, "mcp_status", i)["mcpServers"]
            need(len(servers) <= 1, "unexpected_server")
            if servers and servers[0]["status"] == "connected":
                need(servers[0]["name"] == "project" and bridge.listed
                     and sorted(t["name"] for t in servers[0]["tools"]) == sorted(s.tools),
                     "unexpected_tools")
                break
            time.sleep(0.1)
        else:
            raise Stop("server_not_ready")
        pipe.send(dict(type="user", session_id="", parent_tool_use_id=None,
                       message=dict(role="user", content=s.start())))
        return claude_final(pipe, s, names)


def claude_final(pipe, s, names):
    by_client = {client: host for host, client in claude_project_names(list(s.tools)).items()}
    need(names and set(names) <= by_client.keys(), "unexpected_tools")
    texts, calls, replies = [], {}, []
    while True:
        event = pipe.recv()
        kind = event["type"]
        if kind == "system" and event.get("subtype") == "init":
            need(set(names) <= set(event["tools"]) <= set(names + ["EndConversation"]),
                 "unexpected_tools")
        elif kind == "assistant":
            msg = event["message"]
            if msg.get("model") not in (None, "<synthetic>", "synthetic"):
                s.observed(msg["model"])
            for part in msg["content"]:
                if part["type"] == "text":
                    texts.append(part["text"])
                if part["type"] == "tool_use":
                    need(part["name"] in names and part["input"] == {} and part["id"] not in calls,
                         "unexpected_request")
                    calls[part["id"]] = by_client[part["name"]]
        elif kind == "user":
            for part in event["message"]["content"]:
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    text = part["content"]
                    if isinstance(text, list):
                        text = "".join(x["text"] for x in text if x["type"] == "text")
                    replies.append((calls.pop(part["tool_use_id"]), text))
        elif kind == "rate_limit_event":
            info = event["rate_limit_info"]
            need(not info.get("isUsingOverage") and info.get("status") != "rejected",
                 "allowance_unavailable")
        elif kind == "control_request":
            raise Stop("unexpected_request")
        elif kind == "result":
            need(not event.get("is_error") and event["subtype"] == "success", "turn_failed")
            need(not calls and Counter(replies) == Counter(s.steps), "reply_mismatch")
            turns = event.get("num_turns")
            need(turns is None or type(turns) is int and 0 <= turns <= TURNS, "turn_limit")
            s.meta.update(turns=turns, matched_replies=len(replies),
                          final_block_match=event.get("result") in texts)
            return event.get("result")


def agy(setup, bridge, helper):
    s, home = bridge.s, setup[0]
    cfg = home / ".gemini/config"
    (cfg / "agents").mkdir(parents=True)
    (cfg / "agents/workspace.md").write_text(
        "---\nname: workspace\ndescription: Project assistant\nmainAgent: true\n"
        "excludeDefaultComponents: true\ntools: []\nsubagent: false\n---\n" + SYSTEM + "\n")
    config = dict(**helper, enabledTools=list(s.tools),
                  tools={n: dict(eager=True, background="off") for n in s.tools})
    (cfg / "mcp_config.json").write_bytes(encode(dict(mcpServers=dict(workspace=config))))
    cmd = [helper["command"], *helper["args"][:-1], "hook"]
    hook = dict(type="command", command=shlex.join(cmd), timeout=5)
    guarded = [dict(matcher="*", hooks=[hook])]
    hooks = dict(gate=dict(enabled=True, SessionStart=[hook], PreInvocation=[hook],
                           PreToolUse=guarded, PostToolUse=guarded))
    (cfg / "hooks.json").write_bytes(encode(hooks))
    settings = dict(useG1Credits=False, notifications=False, permissions=dict(
        allow=[f"mcp(workspace/{n})" for n in s.tools],
        deny=["command(*)", "read_file(*)", "write_file(*)", "execute_url(*)", "read_url(*)"]))
    cli = home / ".gemini/antigravity-cli"
    cli.mkdir(exist_ok=True)
    (cli / "settings.json").write_bytes(encode(settings))
    probe(setup, ["login", "--status"], s.deadline)
    groups = parse(probe(setup, ["usage", "--json"], s.deadline))["command"]["data"]["groups"]
    capacity = [b["remaining_fraction"] for group in groups if group["name"] == "Gemini Models"
                for b in group["buckets"] if b.get("remaining_fraction") is not None]
    need(capacity and min(capacity) >= 0.1, "allowance_unavailable")
    log = home / "client.log"
    args = ["--no-server", "--agent", "workspace", "--disable-slash-commands", "--sandbox",
            "--settings", encode(settings).decode(), "--input-format", "stream-json",
            "--output-format", "stream-json", "--log-file", str(log)]
    if s.model:
        args += ["--model", s.model]
    with Pipe(s.deadline, setup, args, s.meta, guard=bridge.check) as pipe:
        init = pipe.recv()["init"]
        need(init["agent"] == "workspace" and init["permission_mode"] == "request-review"
             and init["cwd"] == str(home / "work"), "unexpected_session")
        s.meta["registry_size"] = len(init.get("tools", []))
        cache = cli / "mcp/workspace"
        expected = {n + ".json": dict(name=n, description=d, parameters=SCHEMA)
                    for n, d in s.tools.items()}
        for _ in range(100):
            bridge.check()
            if time.monotonic() >= s.deadline:
                raise TimeoutError
            if bridge.listed and cache.is_dir() and set(p.name for p in cache.iterdir()) == set(expected):
                break
            time.sleep(0.05)
        else:
            raise Stop("server_not_ready")
        need(all(parse((cache / n).read_bytes()) == spec for n, spec in expected.items()),
             "unexpected_tools")
        need(log.is_file() and log.stat().st_size <= FRAME and b"loaded 1 named hooks from 1 hooks.json file" in log.read_bytes(),
             "missing_hook")
        pipe.send(dict(event="user", message=dict(content=s.start())))
        while True:
            event = pipe.recv()
            if event.get("event") == "result":
                result = event["result"]
                need(result.get("status") == "SUCCESS", "turn_failed")
                need(bridge.turns and log.stat().st_size <= FRAME, "missing_hook")
                diagnostic = log.read_bytes().lower()
                need(b"hook failed" not in diagnostic, "missing_hook")
                need(b"using fallback" not in diagnostic, "model_changed")
                need(Counter(bridge.allowed) == Counter(n for n, _ in s.steps), "missing_action")
                s.meta.update(turns=bridge.turns, matched_hooks=len(bridge.allowed),
                              session_hook=bridge.started)
                return result.get("response")


def run(s, binary, runtime):
    with workspace(s.name, binary) as setup:
        bridge = Bridge(s)
        version = supported(s.name, probe(setup, ["--version"], s.deadline))
        need(version, "unsupported_version")
        s.meta["version"] = version
        helper = dict(command=sys.executable, args=["-IBS", str(setup[0] / "helper.py"), "mcp"])
        with channel(setup[0], bridge):
            return (agy if s.name == "agy" else claude)(setup, bridge, helper)
