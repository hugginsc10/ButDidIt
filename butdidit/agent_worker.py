"""Standalone helpers copied out of the package into one disposable client home."""

import json
import re
import socket
import sys
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LIMIT = 2 * 1024 * 1024


def read():
    data = sys.stdin.buffer.readline(LIMIT + 1)
    if not data:
        raise EOFError
    if len(data) > LIMIT:
        raise ValueError
    return data


def exchange(kind, line):
    # No listener on the network. The socket is private to this installation of the helper.
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(30)
        sock.connect(str(ROOT / "channel"))
        sock.sendall(kind + line.rstrip(b"\r\n") + b"\n")
        with sock.makefile("rb") as source:
            reply = source.readline(LIMIT + 1)
            if not reply.endswith(b"\n") or len(reply) > LIMIT:
                raise ValueError
            return reply


def mcp():
    while True:
        try:
            data = read()
        except EOFError:
            return
        reply = exchange(b"M", data)
        if reply != b"\n":
            sys.stdout.buffer.write(reply)
            sys.stdout.buffer.flush()


def hook():
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError
        return dict(pairs)

    try:
        data = sys.stdin.buffer.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ValueError
        reply = exchange(b"H", json.dumps(json.loads(data, object_pairs_hook=unique)).encode())
        sys.stdout.buffer.write(reply)
    except Exception:
        print('{"decision":"deny","terminationBehavior":"terminate"}')


def hermes():
    # This adapter runs only in the operator's isolated, version-checked Hermes Python.
    channel, sys.stdout = sys.stdout, sys.stderr

    def send(**obj):
        print(json.dumps(obj), file=channel, flush=True)

    cfg = json.loads(read())
    sys.path[:0] = cfg["roots"]
    import hermes_cli

    if hermes_cli.__version__ != cfg["version"]:
        raise RuntimeError
    import run_agent
    from hermes_cli import auth

    tools = [dict(type="function", function=dict(name=n, description=d, parameters=cfg["schema"]))
             for n, d in cfg["tools"].items()]
    lock = threading.Lock()
    returned = []

    def call(name, args, *unused, **kwargs):
        with lock:
            send(op=name, args=args)
            result = json.loads(read())["reply"]
            returned.append(result)
            return result

    # The runtime imports the operator's existing Codex login read-only. Never export it.
    if auth.DEFAULT_CODEX_BASE_URL != "https://chatgpt.com/backend-api/codex":
        raise RuntimeError
    login = auth._import_codex_cli_tokens()
    if not login:
        raise RuntimeError
    run_agent.get_tool_definitions = lambda **kwargs: tools
    run_agent.handle_function_call = call

    class BoundAgent(run_agent.AIAgent):
        reported = None
        notices = 0
        calls = 0

        def _build_system_prompt(self, *args, **kwargs):
            return cfg["system"]

        def _run_codex_stream(self, api_kwargs, *args, **kwargs):
            self.calls += 1
            offered = [tool["name"] for tool in api_kwargs["tools"]]
            if (sorted(offered) != sorted(cfg["tools"]) or self.calls > cfg["limit"]
                    or api_kwargs["model"] != cfg["model"]):
                raise RuntimeError
            replies = [item["output"] for item in api_kwargs["input"]
                       if item.get("type") == "function_call_output"]
            # Native loop warnings can be appended even when error is null.
            # Check the complete body, forward the native string untouched.
            self.notices = 0
            if len(replies) != len(returned):
                raise RuntimeError
            for actual, original in zip(replies, returned):
                if actual != original:
                    suffix = actual[len(original):]
                    if not actual.startswith(original) or not re.fullmatch(
                        r"\n\n\[Tool loop warning: repeated_exact_failure_warning; "
                        r"count=[2-6]; (scan|inspect) has failed [2-6] times [^\]\n]{1,240}\]",
                        suffix,
                    ):
                        raise RuntimeError
                    self.notices += 1
            result = super()._run_codex_stream(api_kwargs, *args, **kwargs)
            self.reported = getattr(result, "model", None)
            if self.reported != cfg["model"]:
                raise RuntimeError
            return result

    agent = BoundAgent(
        model=cfg["model"], provider="openai-codex", api_mode="codex_responses",
        base_url=auth.DEFAULT_CODEX_BASE_URL, api_key=login["access_token"],
        enabled_toolsets=[], max_iterations=cfg["limit"], skip_memory=True,
        skip_context_files=True, save_trajectories=False, checkpoints_enabled=False,
        fallback_model=None, quiet_mode=True, platform="cli",
    )
    agent._api_max_retries = 1
    if set(agent.valid_tool_names) != set(cfg["tools"]):
        raise RuntimeError
    send(ready=sorted(agent.valid_tool_names), version=hermes_cli.__version__)
    result = agent.run_conversation(user_message=json.loads(read())["prompt"], conversation_history=[])
    ok = bool(result.get("completed") and not result.get("failed") and not result.get("error"))
    send(completed=ok, model=agent.reported, notices=agent.notices, turns=agent.calls,
         answer=result.get("final_response") if ok else None)


if __name__ == "__main__":
    {"hook": hook, "mcp": mcp, "hermes": hermes}[sys.argv[1]]()
