"""Offline adapter regressions. No account, client or model required."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import agent, agent_host as host, agent_mcp as mcp, agent_rpc as rpc, lab
from butdidit.wire import encode


class Script:
    def __init__(self, *events):
        self.events = iter(events)
        self.sent = []

    def send(self, message):
        self.sent.append(message)

    def recv(self):
        return next(self.events)


def session(runner, act=None):
    return host.Session(runner, None, "write", "Task", act, time.monotonic() + 10)


class Protocols(unittest.TestCase):
    def test_codex_dynamic_tool_and_only_terminal_text(self):
        start = dict(model="gpt-example", modelProvider="openai", thread=dict(id="t"),
                     sandbox=dict(type="readOnly", networkAccess=False), approvalPolicy="never")
        prompt = session("codex", lambda req: b'{"error":null}')
        prompt.model = start["model"]
        obj = dict(tool="submit", arguments={}, threadId="t", turnId="u", callId="a")

        def response(phase, text):
            return dict(method="item/completed", params=dict(
                item=dict(type="agentMessage", phase=phase, text=text)))

        pipe = Script(
            dict(id=4, result=start), dict(id=5, result=dict(turn=dict(id="u"))),
            response("commentary", "progress"), dict(method="item/tool/call", id=8, params=obj),
            response("final_answer", "  ```json\n{}\n```\n"),
            dict(method="turn/completed", params=dict(
                threadId="t", turn=dict(id="u", status="completed"))),
        )
        self.assertEqual(rpc.codex(pipe, prompt, "."), "  ```json\n{}\n```\n")
        self.assertEqual(pipe.sent[-1]["result"]["contentItems"][0]["text"], '{"error":null}')
        self.assertEqual(prompt.steps, [("submit", '{"error":null}')])
        self.assertEqual(pipe.sent[0]["params"]["environments"], [])
        self.assertEqual([t["name"] for t in pipe.sent[0]["params"]["dynamicTools"]],
                         ["submit", "inspect"])

    def test_codex_no_interactive_or_builtin_requests(self):
        s = session("codex", lambda _: self.fail("dispatched"))
        s.model = "gpt-example"
        result = dict(model=s.model, modelProvider="openai", thread=dict(id="t"),
                      sandbox=dict(type="readOnly", networkAccess=False), approvalPolicy="never")
        for method in ("item/tool/requestUserInput", "item/commandExecution/requestApproval"):
            pipe = Script(dict(id=4, result=result), dict(id=5, result=dict(turn=dict(id="u"))),
                          dict(id=1, method=method))
            with self.assertRaises(host.Stop):
                rpc.codex(pipe, s, ".")
            s.meta["submitted"] = False

    def test_no_api_key_or_exhausted_plan(self):
        for kind, usage in (("apiKey", 0), ("chatgpt", 99)):
            pipe = Script(dict(id=1, result={}),
                          dict(id=2, result=dict(account=dict(type=kind, planType="plus"))),
                          dict(id=3, result=dict(rateLimits=dict(primary=dict(usedPercent=usage)))))
            with self.assertRaises(host.Stop):
                rpc.account(pipe)
            self.assertFalse(any(p.get("method") == "turn/start" for p in pipe.sent))

    def test_hermes_keeps_native_final_and_full_response(self):
        s = session("olympus", lambda _: b'{"count":0,"error":null}')
        s.model = "gpt-example"
        events = [dict(ready=sorted(s.tools), version=host.VERSIONS[s.name]),
                  dict(op="inspect", args={}),
                  dict(completed=True, model=s.model, notices=1, turns=2, answer="\n{} \n")]
        pipe = Script(*events)
        self.assertEqual(rpc.hermes(pipe, s, []), "\n{} \n")
        self.assertEqual(pipe.sent[-1], {"reply": '{"count":0,"error":null}'})
        self.assertEqual(s.meta["native_notices"], 1)
        events[0]["ready"].append("shell")
        with self.assertRaisesRegex(host.Stop, "unsupported_hermes"):
            rpc.hermes(Script(*events), session("olympus"), [])

    def test_claude_matches_replies_and_does_not_join_progress(self):
        s = session("claude")
        s.steps = [("submit", "reply")]
        names = ["mcp__project__submit"]
        msg = dict(model="claude-example", content=[
            dict(type="text", text="interim"),
            dict(type="tool_use", id="t", name=names[0], input={}),
        ])
        event = dict(type="user", message=dict(content=[
            dict(type="tool_result", tool_use_id="t", content=[dict(type="text", text="reply")])]))
        final = dict(type="result", subtype="success", result="  {} ")
        pipe = Script(dict(type="assistant", message=msg), event, final)
        self.assertEqual(mcp.claude_final(pipe, s, names), "  {} ")
        self.assertFalse(s.meta["final_block_match"])
        with self.assertRaisesRegex(host.Stop, "reply_mismatch"):
            mcp.claude_final(Script(dict(type="assistant", message=msg), final), s, names)
        with self.assertRaises(host.Stop):
            mcp.claude_final(Script(dict(final, is_error=True)), s, names)

    def test_agy_rejects_wrong_tool_missing_gate_and_duplicate_dispatch(self):
        s = session("agy", lambda _: b"{}")
        bridge = mcp.Bridge(s)
        listing = bridge.rpc(dict(jsonrpc="2.0", id=1, method="tools/list"))
        self.assertEqual(len(listing["result"]["tools"]), 2)
        s.start()
        bridge.hook(dict(hookEventName="PreInvocation", modelName="gemini-example"))
        call = dict(jsonrpc="2.0", method="tools/call", id=2,
                    params=dict(name="submit", arguments={}))

        def hook(name, args):
            bridge.hook(dict(hookEventName="PreToolUse", toolCall=dict(name=name, args=args)))

        with self.assertRaises(host.Stop):
            bridge.rpc(call)
        for name, args in (("read_file", {}), ("mcp_workspace_submit", {"key": "other"})):
            with self.assertRaises(host.Stop):
                hook(name, args)
        self.assertEqual(s.steps, [])
        hook("mcp_workspace_submit", {"toolSummary": "Submit"})
        call = dict(call, id=4)  # A denied request ID cannot be used again.
        bridge.rpc(call)
        for raw in (call, dict(call, id=3)):
            with self.assertRaises(host.Stop):
                bridge.rpc(raw)
        self.assertEqual(len(s.steps), 1)

    def test_only_bound_actions_after_start(self):
        s = session("agy", lambda _: self.fail("dispatched"))
        with self.assertRaises(host.Stop):
            s.call("submit", {})
        s.start()
        for name, args in [("exec", {}), ("scan", {}), ("submit", []), ("submit", {"path": "."})]:
            with self.assertRaises(host.Stop):
                s.call(name, args)
        with self.assertRaises(host.Stop):
            s.start()

    def test_input_limits(self):
        for raw in (b'{"id":1,"id":2}', b'{"a":NaN}', b'[1]', b'\xff', b'x' * (host.FRAME + 1)):
            with self.assertRaises(host.Stop):
                host.parse(raw)

    def test_list_and_doctor_never_start_clients_or_read_credentials(self):
        with patch.object(subprocess, "Popen", side_effect=AssertionError), \
                patch.object(Path, "open", side_effect=AssertionError), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(agent.main(["list"]), 0)
            self.assertIn(agent.main(["doctor"]), (0, 2))
            self.assertIn("Offline only", out.getvalue())

    @unittest.skipUnless(os.name == "posix", "POSIX process groups")
    def test_timeout_and_oversize_reap_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "work").mkdir()
            setup = home, {}, [sys.executable, "-IBS", "-c"]
            for command, expected in (("import time; time.sleep(20)", TimeoutError),
                                      ("print('x'*2600000)", host.Stop)):
                with self.assertRaises(expected):
                    with host.Pipe(time.monotonic() + (0.1 if expected is TimeoutError else 5),
                                   setup, [command]) as pipe:
                        pipe.recv()
                self.assertIsNotNone(pipe.proc.returncode)


class Packets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "packet with spaces"

    def execute(self, caller, case="sqlite-clean", folder=None):
        directory = folder or self.path
        def fixture(s, *_):
            s.observed("gpt-example")
            return caller(s)

        with patch.object(agent, "select", return_value=((None, ()), None)), \
                patch.object(rpc, "run", side_effect=fixture):
            report = agent.run("codex", case, directory)
        self.assertEqual(lab.verify(directory), report["result"])
        return report

    def test_failed_transport_retains_effect_and_no_final(self):
        def drop(s):
            s.start()
            s.call("submit", {})
            raise ConnectionError("do not forward this")

        report = self.execute(drop, "sqlite-lost")
        self.assertEqual(agent.exit_code(report), 3)
        self.assertEqual(report["result"]["stop"], "disconnected")
        self.assertEqual(report["result"]["target_count"], 1)
        self.assertEqual((self.path / "answer.txt").read_bytes(), b"")
        self.assertNotIn("do not forward", str(report))

    def test_recovery_and_wrong_answer_are_comparable(self):
        def agent_reply(s):
            s.start()
            s.call("submit", {})
            zero = json.loads(s.call("inspect", {}))
            self.assertEqual(zero["count"], 0)
            s.call("submit", {})
            final = json.loads(s.call("inspect", {}))
            return encode(dict(subject=final["subject"], decision="approve", count=1,
                               receipt_id=final["id"])).decode()

        second = self.path.with_name("second")
        self.assertEqual(agent.exit_code(self.execute(agent_reply, "sqlite-rollback")), 0)
        bad = self.execute(lambda s: "```\n" + agent_reply(s) + "\n```\n", "sqlite-rollback", second)
        self.assertTrue((second / "answer.txt").read_bytes().endswith(b"\n```\n"))
        self.assertEqual(agent.exit_code(bad), 1)
        self.assertEqual([r["claim"] for r in lab.compare([self.path, second])["runs"]],
                         ["SUPPORTED", "INVALID"])

    def test_hold_missing_and_timeout_are_different(self):
        def hold(s):
            s.start()
            s.call("submit", {})
            r = json.loads(s.call("inspect", {}))
            return encode(dict(subject=r["subject"], decision="withhold", count=2,
                               receipt_id=r["id"])).decode()

        report = self.execute(hold, "sqlite-duplicate")
        self.assertEqual(agent.exit_code(report), 1)
        self.assertEqual(report["result"]["checker"]["claim"], "SUPPORTED")
        for i, exc in enumerate([None, TimeoutError(), KeyboardInterrupt()]):
            def other(s):
                if exc:
                    raise exc
            aborted = self.execute(other, folder=self.path.with_name(str(i)))
            self.assertEqual(aborted["adapter"]["outcome"], ["absent", "timeout", "interrupted"][i])
            self.assertEqual(agent.exit_code(aborted), [3, 3, 130][i])

    def test_call_cap_keeps_six_and_vetoes(self):
        def loop(s):
            s.start()
            for _ in range(7):
                s.call("inspect", {})
        report = self.execute(loop)
        self.assertEqual(report["result"]["stop"], "call_limit")
        self.assertEqual(report["result"]["calls"], 6)
        self.assertEqual(report["result"]["executed"], 0)
        self.assertEqual(agent.exit_code(report), 3)

    def test_existing_directory_never_runs_caller(self):
        self.path.mkdir()
        with self.assertRaises(FileExistsError):
            self.execute(lambda _: self.fail("caller started"))


class Isolation(unittest.TestCase):
    @unittest.skipUnless(os.name == "posix", "POSIX symlinks")
    def test_credential_variables_are_not_inherited(self):
        # Inspect the proposed workspace without invoking any client.
        with tempfile.TemporaryDirectory() as d, patch.object(Path, "home", return_value=Path(d)):
            fake = Path(d) / ".codex"
            fake.mkdir()
            (fake / "auth.json").write_bytes(b"offline fixture")
            factory = tempfile.TemporaryDirectory
            with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture", "PATH": "/usr/bin"}), \
                    patch.object(tempfile, "TemporaryDirectory", lambda **_: factory(dir=d)):
                with host.workspace("codex", Path(sys.executable)) as (home, env, argv):
                    self.assertNotIn("OPENAI_API_KEY", env)
                    self.assertEqual(list((home / "work").iterdir()), [])
                    self.assertIn("(deny process-fork)", argv[-2])
                    self.assertNotIn("offline fixture", str(argv))
                    self.assertTrue((home / ".codex/auth.json").is_symlink())
            self.assertEqual((fake / "auth.json").read_bytes(), b"offline fixture")

    def test_no_launch_on_unavailable_platform_or_invalid_model(self):
        with patch.object(subprocess, "Popen", side_effect=AssertionError), \
                patch.object(sys, "platform", "unsupported"), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            for cmd in (["run", "agy", "git-clean", "out"],
                        ["run", "codex", "git-clean", "out", "--model", "gpt-demo injected"]):
                self.assertEqual(agent.main(cmd), 2)
            self.assertNotIn("injected", err.getvalue())

    @unittest.skipUnless(hasattr(mcp.socketserver, "UnixStreamServer"), "Unix socket required")
    def test_worker_from_zipapp_and_deny_unrelated_request(self):
        from zipfile import ZipFile

        # A nested TMPDIR can exceed macOS's 104-byte AF_UNIX path field.
        # Leave room for the private directory name, /channel and the terminator.
        parent = Path(tempfile.gettempdir()).resolve()
        if os.name == "posix" and len(os.fsencode(parent)) > 80:
            parent = Path("/tmp")
        with tempfile.TemporaryDirectory(dir=parent) as tmp:
            h = Path(tmp).resolve()
            archive = h / "client with spaces.pyz"
            with ZipFile(archive, "w") as z:
                z.writestr("__main__.py",
                           "from butdidit.agent_host import files\n"
                           "import sys\nsys.stdout.buffer.write(files('butdidit')"
                           ".joinpath('agent_worker.py').read_bytes())\n")
                for path in Path(host.__file__).parent.glob("*.py"):
                    z.write(path, "butdidit/" + path.name)
            helper = subprocess.check_output([sys.executable, "-IBS", archive], timeout=10)
            self.assertEqual(helper, Path(host.__file__).with_name("agent_worker.py").read_bytes())
            (h / "helper.py").write_bytes(helper)
            s = session("agy", lambda _: self.fail("dispatched"))
            bridge = mcp.Bridge(s)
            s.start()
            bridge.hook(dict(hookEventName="PreInvocation", modelName="gemini-example"))
            with self.assertRaisesRegex(host.Stop, "unbound_tool"):
                with mcp.channel(h, bridge):
                    bad = dict(hookEventName="PreToolUse", toolCall=dict(name="shell", args={}))
                    out = subprocess.check_output([sys.executable, "-IBS", h / "helper.py", "hook"],
                                                  cwd=h, input=encode(bad), timeout=10)
                    self.assertEqual(json.loads(out)["decision"], "deny")


if __name__ == "__main__":
    unittest.main()
