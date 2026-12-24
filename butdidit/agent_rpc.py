"""Codex app-server and the isolated Hermes bridge. Only two bound tools per run."""

from .agent_host import (
    SCHEMA, SYSTEM, TURNS, VERSIONS, Pipe, Stop, encode, locate, need, probe, supported, workspace,
)


def configure(home, model):
    # Text-only catalog for the CLI's direct dynamic-tool protocol.
    base = home / ".codex"
    entry = dict(
        slug=model, display_name=model, description="Project", default_reasoning_level="medium",
        supported_reasoning_levels=[dict(effort="medium", description="Standard")],
        shell_type="disabled", visibility="list", supported_in_api=True, priority=1,
        default_reasoning_summary="none", support_verbosity=False, base_instructions=SYSTEM,
        truncation_policy=dict(mode="tokens", limit=10000), experimental_supported_tools=[],
        input_modalities=["text"], supports_search_tool=False, use_responses_lite=False,
        node_repl_disabled=True, include_skills_usage_instructions=False,
        include_apps_usage_instructions=False, include_plugin_usage_instructions=False,
    )
    (base / "models.json").write_bytes(encode({"models": [entry]}))
    disable = (
        "apps plugins memories shell_tool shell_snapshot code_mode code_mode_host "
        "incremental_tools incremental_tools_legacy sleep_tool in_app_browser browser_use "
        "request_permissions_tool unified_exec hooks goals view_image image_generation "
        "multi_agent_v2 external_agent_memory_import"
    )
    (base / "config.toml").write_text(f"""
model_catalog_json = "{base}/models.json"
model_reasoning_effort = "medium"
forced_login_method = "chatgpt"
cli_auth_credentials_store = "file"
web_search = "disabled"
sandbox_mode = "read-only"
approval_policy = "never"
project_doc_max_bytes = 0
check_for_update_on_startup = false
[analytics]
enabled = false
[agents]
enabled = false
[features]
""" + "".join(f"{x} = false\n" for x in disable.split()))


def rpc(pipe, number, method, params):
    pipe.send(dict(id=number, method=method, params=params))
    while True:
        obj = pipe.recv()
        if "id" in obj:
            need("method" not in obj and obj["id"] == number and "error" not in obj,
                 "rpc_rejected")
            return obj["result"]


def account(pipe):
    rpc(pipe, 1, "initialize", dict(clientInfo=dict(name="local_project", version="1"),
                                   capabilities=dict(experimentalApi=True)))
    pipe.send({"method": "initialized"})
    login = rpc(pipe, 2, "account/read", {"refreshToken": False}).get("account") or {}
    need(login.get("type") == "chatgpt" and login.get("planType") in {"plus", "pro", "promax"},
         "need_chatgpt_subscription")
    data = rpc(pipe, 3, "account/rateLimits/read", {})
    limits = data["rateLimits"]
    windows = [limits[k] for k in ("primary", "secondary") if limits.get(k)]
    need(data.get("ordinaryUsageAllowed") is not False and not limits.get("spendControlReached")
         and not limits.get("rateLimitReachedType") and windows
         and all(0 <= w["usedPercent"] < 95 for w in windows), "allowance_unavailable")


def codex(pipe, session, work):
    tools = [dict(type="function", name=k, inputSchema=SCHEMA, description=v, deferLoading=False)
             for k, v in session.tools.items()]
    start = rpc(pipe, 4, "thread/start", dict(
        model=session.model, modelProvider="openai", cwd=str(work),
        approvalPolicy="never", sandbox="read-only", ephemeral=True, environments=[],
        dynamicTools=tools, baseInstructions=SYSTEM, useSearchMcp=False,
        allowProviderModelFallback=False,
    ))
    need(start["modelProvider"] == "openai" and start["model"] == session.model
         and start["sandbox"] == {"type": "readOnly", "networkAccess": False}
         and start["approvalPolicy"] == "never" and not start.get("instructionSources"),
         "unexpected_thread")
    session.observed(start["model"])
    thread = start["thread"]["id"]
    turn = rpc(pipe, 5, "turn/start", dict(
        threadId=thread, environments=[],
        input=[dict(type="text", text=session.start(), text_elements=[])],
    ))["turn"]["id"]
    answer, used, seen = None, 0, set()
    while True:
        obj = pipe.recv()
        method, p = obj.get("method"), obj.get("params") or {}
        if "id" in obj:
            need(method == "item/tool/call" and answer is None
                 and p["threadId"] == thread and p["turnId"] == turn
                 and not p.get("namespace") and p["callId"] not in seen, "unexpected_request")
            seen.add(p["callId"])
            text = session.call(p["tool"], p["arguments"])
            pipe.send(dict(id=obj["id"], result=dict(
                success=True, contentItems=[dict(type="inputText", text=text)])))
        elif method in ("item/started", "item/completed"):
            item = p["item"]
            need(item["type"] in ("agentMessage", "reasoning", "userMessage", "dynamicToolCall"),
                 "unexpected_item")
            if method == "item/completed" and item["type"] == "agentMessage":
                if item.get("phase") != "commentary":
                    need(answer is None, "ambiguous_final")
                    answer = item["text"]
        elif method in ("model/rerouted", "error"):
            raise Stop("native_error")
        elif method == "thread/tokenUsage/updated":
            used += 1
            need(used <= TURNS, "turn_limit")
        elif method == "turn/completed":
            need(p["threadId"] == thread and p["turn"]["id"] == turn
                 and p["turn"]["status"] == "completed", "turn_failed")
            session.meta["usage_events"] = used
            return answer


def hermes(pipe, session, roots):
    pipe.send(dict(roots=[str(r) for r in roots], model=session.model, version=VERSIONS["olympus"],
                   system=SYSTEM, tools=session.tools, schema=SCHEMA, limit=TURNS))
    ready = pipe.recv()
    need(ready.get("ready") == sorted(session.tools) and ready["version"] == VERSIONS["olympus"],
         "unsupported_hermes")
    session.meta["version"] = ready["version"]
    pipe.send({"prompt": session.start()})
    while True:
        obj = pipe.recv()
        if "op" in obj:
            pipe.send({"reply": session.call(obj["op"], obj["args"])})
        else:
            need(obj.get("completed") is True and 0 < obj["turns"] <= TURNS, "turn_failed")
            session.observed(obj["model"])
            need(session.meta["model"] == session.model, "model_changed")
            session.meta.update(turns=obj["turns"], native_notices=obj["notices"])
            return obj["answer"]


def run(session, binary, runtime):
    cli = binary if session.name == "codex" else locate("codex", "missing_codex")
    with workspace("codex", cli) as setup:
        version = supported("codex", probe(setup, ["--version"], session.deadline))
        need(version, "unsupported_codex")
        home = setup[0]
        configure(home, session.model)
        with Pipe(session.deadline, setup, ["app-server", "--stdio"],
                  session.meta if session.name == "codex" else None) as pipe:
            account(pipe)
            if session.name == "codex":
                session.meta["version"] = version
                return codex(pipe, session, home / "work")
            session.meta["codex_version"] = version
    with workspace("olympus", binary, runtime) as setup:
        args = ["-IBS", str(setup[0] / "helper.py"), "hermes"]
        with Pipe(session.deadline, setup, args, session.meta) as pipe:
            return hermes(pipe, session, runtime)
