"""Offline adapter regressions. No account, client or model required."""

import contextlib
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import agent, agent_host as host, agent_mcp as mcp, agent_rpc as rpc, lab
from butdidit.wire import Invalid, encode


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

    def test_claude_only_matches_the_bound_project_tool(self):
        s = session("claude")
        with self.assertRaisesRegex(host.Stop, "unexpected_tools"):
            mcp.claude_final(Script(), s, [])
        for name in ("mcp__other__submit", "mcp__project__other", "mcp__project__mcp__project__submit"):
            with self.assertRaisesRegex(host.Stop, "unexpected_tools"):
                mcp.claude_final(Script(), s, [name])
            msg = dict(content=[dict(type="tool_use", id="t", name=name, input={})])
            with self.assertRaisesRegex(host.Stop, "unexpected_request"):
                mcp.claude_final(Script(dict(type="assistant", message=msg)), s,
                                 ["mcp__project__submit"])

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

    def execute(self, caller, case="sqlite-clean", folder=None, *, runner="codex"):
        directory = folder or self.path
        def fixture(s, *_):
            s.observed("gpt-example")
            return caller(s)

        with patch.object(agent, "select", return_value=((None, ()), None)), \
                patch.object(rpc, "run", side_effect=fixture):
            report = agent.run(runner, case, directory)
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

        for runner in ("codex", "olympus"):
            with self.subTest(runner=runner):
                report = self.execute(loop, folder=self.path.with_name(runner), runner=runner)
                self.assertEqual(report["adapter"]["problem"], "call_limit")
                self.assertEqual(report["result"]["stop"], "call_limit")
                self.assertEqual(report["result"]["calls"], 6)
                self.assertEqual(report["result"]["executed"], 0)
                self.assertEqual(agent.exit_code(report), 3)

    def test_premature_adapter_limit_cannot_seal_a_short_run(self):
        def premature(s):
            s.start()
            s.call("submit", {})
            s.call("inspect", {})
            raise lab.CallLimit()

        with self.assertRaisesRegex(Invalid, "^invalid_stop$"):
            self.execute(premature)
        self.assertEqual({p.name for p in self.path.iterdir()}, {"incomplete.json"})
        partial = json.loads((self.path / "incomplete.json").read_bytes())
        self.assertEqual((partial["status"], len(partial["calls"])), ("incomplete", 2))

    def test_existing_directory_never_runs_caller(self):
        self.path.mkdir()
        with self.assertRaises(FileExistsError):
            self.execute(lambda _: self.fail("caller started"))


def socket_home():
    parent = Path(tempfile.gettempdir()).resolve()
    return tempfile.TemporaryDirectory(dir="/tmp" if len(os.fsencode(parent)) > 80 else parent)


@unittest.skipUnless(hasattr(mcp.socketserver, "UnixStreamServer"), "Unix socket required")
class Transport(unittest.TestCase):
    def setUp(self):
        tmp = socket_home()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "work").mkdir()

    def frame(self, data, kind=b"M"):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(3)
            sock.connect(str(self.home / "channel"))
            sock.sendall(kind + (data if isinstance(data, bytes) else encode(data)) + b"\n")
            with sock.makefile("rb") as source:
                wire = source.readline()
        self.assertTrue(wire.endswith(b"\n"))
        return None if wire == b"\n" else json.loads(wire)

    def request(self, number, op):
        return self.frame(dict(jsonrpc="2.0", id=number, method="tools/call",
                               params=dict(name=op, arguments={})))

    def exercise(self, adapter, runner="claude"):
        path = self.home / "packet"
        with patch.object(agent, "select", return_value=((None, ()), None)), \
                patch.object(mcp, "run", side_effect=adapter):
            report = agent.run(runner, "sqlite-clean", path, timeout=4)
        self.assertEqual(lab.verify(path), report["result"])
        self.assertEqual((path / "answer.txt").read_bytes(), b"")
        self.assertEqual(report["result"]["runner"], "absent")
        return report

    def test_seventh_call_returns_correlated_error_and_vetoes_final(self):
        replies = []

        def adapter(s, *_):
            s.start()
            s.observed("claude-example")
            with mcp.channel(self.home, mcp.Bridge(s)):
                self.frame(dict(jsonrpc="2.0", id="list", method="tools/list"))
                for i in range(6):
                    replies.append(self.request(i, "inspect" if i else "submit"))
                replies.append(self.request("last", "submit"))
                replies.append(self.frame(dict(jsonrpc="2.0", method="notifications/cancelled")))
                replies.append(self.request(8, "submit"))
                return '{"decision":"approve"}'

        report = self.exercise(adapter)
        self.assertTrue(all("result" in r for r in replies[:6]))
        for i, expected in ((6, "last"), (8, 8)):
            self.assertEqual(set(replies[i]), {"jsonrpc", "id", "error"})
            self.assertEqual((replies[i]["jsonrpc"], replies[i]["id"]), ("2.0", expected))
            self.assertIs(type(replies[i]["error"]["code"]), int)
        self.assertIsNone(replies[7])
        self.assertEqual(report["adapter"]["denial"], "call_limit")
        self.assertEqual(report["adapter"]["problem"], "call_limit")
        self.assertEqual(report["result"]["stop"], "call_limit")
        self.assertEqual(report["result"]["calls"], 6)
        self.assertEqual(report["result"]["executed"], 6)
        self.assertEqual(report["result"]["target_count"], 1)
        self.assertEqual(agent.exit_code(report), 3)

    def agy_start(self, s):
        s.start()
        self.frame(dict(jsonrpc="2.0", id="list", method="tools/list"))
        self.assertEqual(self.frame(dict(hookEventName="PreInvocation",
                                         modelName="gemini-example"), b"H"), {})

    def agy_hook(self, name):
        return self.frame(dict(hookEventName="PreToolUse",
                               toolCall=dict(name="mcp_workspace_" + name, args={})), b"H")

    def test_agy_seventh_hook_counts_recorded_requests_not_authorizations_or_effects(self):
        for dispatched, write, after_denial, reason, stop in (
            (6, True, None, "call_limit", "call_limit"),
            (6, True, KeyboardInterrupt, "call_limit", "call_limit"),
            (6, False, ConnectionError, "call_limit", "call_limit"),  # Six rejected inspections.
            (5, True, None, "hook_limit", "disconnected"),  # One hook is still pending.
            (0, False, None, "hook_limit", "disconnected"),
        ):
            def client(s, *_):
                with mcp.channel(self.home, mcp.Bridge(s)):
                    self.agy_start(s)
                    for i in range(6):
                        op = "submit" if write and i == 0 else "inspect"
                        self.assertEqual(self.agy_hook(op), {})
                        if i < dispatched:
                            self.assertIn("result", self.request(i, op))
                    self.assertEqual(self.agy_hook("submit"),
                                     {"decision": "deny", "terminationBehavior": "terminate"})
                    if after_denial:
                        raise after_denial()
                    self.assertIn("error", self.request("late", "submit"))
                    return '{"decision":"approve"}'

            with self.subTest(dispatched=dispatched, write=write, after=after_denial), \
                    socket_home() as tmp, \
                    patch.object(self, "home", Path(tmp).resolve()):
                report = self.exercise(client, "agy")
                meta, result = report["adapter"], report["result"]
                self.assertEqual((meta["denial"], meta["problem"]), (reason, reason))
                self.assertEqual((result["stop"], meta["outcome"]), (stop, stop))
                self.assertEqual(result["calls"], dispatched)
                self.assertEqual(result["executed"], dispatched if write else 0)
                self.assertEqual(result["target_count"], int(write))
                self.assertEqual((result["permission"], agent.exit_code(report)), ("WITHHOLD", 3))

    def test_agy_six_requests_do_not_imply_an_overrun(self):
        def client(s, *_):
            with mcp.channel(self.home, mcp.Bridge(s)):
                self.agy_start(s)
                for i in range(6):
                    op = "inspect" if i else "submit"
                    self.assertEqual(self.agy_hook(op), {})
                    last = json.loads(self.request(i, op)["result"]["content"][0]["text"])
                if stop_signal:
                    raise stop_signal()
                return encode(dict(subject=last["subject"], decision="approve", count=1,
                                   receipt_id=last["id"])).decode()

        for stop_signal, stop, code in ((None, None, 0), (ConnectionError, "disconnected", 3),
                                        (KeyboardInterrupt, "interrupted", 130)):
            with self.subTest(stop=stop), socket_home() as tmp, \
                    patch.object(self, "home", Path(tmp).resolve()), \
                    patch.object(agent, "select", return_value=((None, ()), None)), \
                    patch.object(mcp, "run", side_effect=client):
                path = self.home / "packet"
                report = agent.run("agy", "sqlite-clean", path)
                result = report["result"]
                self.assertEqual(result, lab.verify(path))
                self.assertEqual((result["calls"], result["target_count"]), (6, 1))
                self.assertEqual(result.get("stop"), stop)
                self.assertEqual(agent.exit_code(report), code)

    def test_stalled_claude_read_aborts_before_deadline(self):
        # The fake client fails setup over MCP and stalls halfway through a stdout frame.
        program = """
import socket, sys, time
sys.stdin.readline()
sys.stdout.write('{')
sys.stdout.flush()
with socket.socket(socket.AF_UNIX) as c:
    c.connect('../channel')
    c.sendall(b'M{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"submit"}}\\n')
    c.recv(1024)
time.sleep(20)
"""
        status = encode(dict(loggedIn=True, authMethod="claude.ai", apiProvider="firstParty",
                             subscriptionType="pro"))
        setup = self.home, {}, [sys.executable, "-IBS", "-c", program]

        def adapter(s, *_):
            b = mcp.Bridge(s)
            with mcp.channel(self.home, b), patch.object(mcp, "probe", return_value=status):
                return mcp.claude(setup, b, {})

        report = self.exercise(adapter)
        self.assertLess(report["adapter"]["elapsed_ms"], 3000)
        self.assertEqual(report["adapter"]["problem"], "unbound_request")
        self.assertIsNotNone(report["adapter"]["process_exit"])
        self.assertFalse(report["adapter"]["submitted"])
        self.assertEqual(report["result"]["stop"], "disconnected")
        self.assertEqual(report["result"]["calls"], 0)
        self.assertEqual(agent.exit_code(report), 3)

    def test_inflight_failure_vetoes_valid_final_at_shutdown(self):
        from threading import Event

        pending, release = Event(), Event()
        shutdown = mcp.socketserver.UnixStreamServer.shutdown

        def drain(server):
            release.set()
            shutdown(server)

        def delayed(data):
            pending.set()
            release.wait(3)
            raise RuntimeError("private-value")

        def adapter(s, *_):
            s.start()
            s.observed("claude-example")
            s.call("submit", {})
            row = json.loads(s.call("inspect", {}))
            b = mcp.Bridge(s)
            with socket.socket(socket.AF_UNIX) as peer, patch.object(b, "rpc", delayed), \
                    patch.object(mcp.socketserver.UnixStreamServer, "shutdown", drain), \
                    mcp.channel(self.home, b):
                peer.connect(str(self.home / "channel"))
                peer.sendall(b'M{"jsonrpc":"2.0","method":"ping","id":1}\n')
                self.assertTrue(pending.wait(2))
                return encode(dict(subject=row["subject"], receipt_id=row["id"],
                                   decision="approve", count=1)).decode()

        report = self.exercise(adapter)
        self.assertEqual(report["adapter"]["problem"], "bridge_error")
        self.assertEqual(report["result"]["stop"], "disconnected")
        self.assertEqual(report["result"]["target_count"], 1)
        self.assertNotIn("private-value", str(report))

    def test_invalid_frames_and_notifications(self):
        s = session("claude", lambda _: self.fail("unexpected dispatch"))
        with mcp.channel(self.home, mcp.Bridge(s)):
            self.assertIsNone(self.frame(dict(jsonrpc="2.0", method="notifications/initialized")))
            self.assertEqual(self.frame(dict(jsonrpc="2.0", id=0, method="ping"))["id"], 0)
        for data, ident, code in [
            (b"invalid private-value", None, -32700),
            (b"[]", None, -32600),
            (dict(jsonrpc="2.0", id=True, method="ping"), None, -32600),
            (dict(jsonrpc="2.0", id=None, method="tools/list"), None, -32600),
            (dict(jsonrpc="2.0", id=0, method="tools/call", params="private-value"), 0, -32602),
            (dict(jsonrpc="2.0", id="r", method="tools/call", params={}), "r", -32602),
        ]:
            with self.subTest(code=code, ident=ident):
                with socket_home() as tmp, patch.object(self, "home", Path(tmp).resolve()):
                    with self.assertRaises(host.Stop), mcp.channel(self.home, mcp.Bridge(s)):
                        answer = self.frame(data)
                    self.assertEqual(answer["jsonrpc"], "2.0")
                    self.assertEqual(answer["id"], ident)
                    self.assertEqual(answer["error"]["code"], code)
                    self.assertNotIn("private-value", str(answer))

    def test_notification_never_dispatches_or_gets_a_response(self):
        s = session("claude", lambda _: self.fail("unexpected dispatch"))
        s.start()
        with self.assertRaises(host.Stop), mcp.channel(self.home, mcp.Bridge(s)):
            self.frame(dict(jsonrpc="2.0", id=1, method="tools/list"))
            reply = self.frame(dict(jsonrpc="2.0", method="tools/call", params=dict(name="submit")))
        self.assertIsNone(reply)
        self.assertFalse(s.steps)

    def test_bridge_retains_timeout_interrupt_and_hides_internal_errors(self):
        for exc, stop, code in [(TimeoutError(), "timeout", 3), (lab.Interrupted(), "interrupted", 130),
                                (RuntimeError("private-value"), "disconnected", 3)]:
            replies = []

            def adapter(s, *_):
                s.start()
                with patch.object(s, "act", side_effect=exc), mcp.channel(self.home, mcp.Bridge(s)):
                    self.frame(dict(jsonrpc="2.0", id=1, method="tools/list"))
                    replies.append(self.request(2, "submit"))

            with self.subTest(stop=stop), socket_home() as tmp, \
                    patch.object(self, "home", Path(tmp).resolve()):
                report = self.exercise(adapter)
                self.assertEqual(replies[0]["id"], 2)
                self.assertIn("error", replies[0])
                self.assertNotIn("private-value", str((replies, report)))
                self.assertEqual(report["result"]["stop"], stop)
                self.assertEqual(agent.exit_code(report), code)


class Isolation(unittest.TestCase):
    def test_dependency_diagnostics_are_specific_and_private(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(sys, "platform", "darwin"), \
                patch.object(host, "SANDBOX", sys.executable), \
                patch.object(subprocess, "Popen", side_effect=AssertionError):
            private = Path(tmp) / "private-value"
            python = private / "bin/python"
            python.parent.mkdir(parents=True)
            python.touch(mode=0o700)
            (private / "lib/python3.12/site-packages").mkdir(parents=True)
            runtime = private / "src"
            (runtime / "hermes_cli").mkdir(parents=True)
            (runtime / "run_agent.py").touch()
            missing = str(private / "absent")
            options = ["--model", "gpt-example"]
            hermes = options + ["--executable", str(python), "--runtime"]
            for runner, args, absent, expected in [
                ("claude", [], "git", "missing_git"),
                ("agy", ["--executable", missing], "", "missing_agy"),
                ("claude", ["--executable", missing], "", "missing_claude"),
                ("codex", options, "codex", "missing_codex"),
                ("olympus", options + ["--executable", missing], "", "missing_hermes_interpreter"),
                ("olympus", hermes + [missing], "", "need_hermes_runtime"),
                ("olympus", hermes + [str(runtime)], "codex", "missing_codex"),
            ]:
                for prefix in (["doctor", runner], ["run", runner, "git-clean", str(private / "out")]):
                    out = io.StringIO()
                    with self.subTest(prefix=prefix[0], reason=expected), \
                            patch.object(host.shutil, "which",
                                         side_effect=lambda n, **_: None if n == absent else sys.executable), \
                            contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                        self.assertEqual(agent.main(prefix + args), 2)
                        self.assertIn(expected, out.getvalue())
                        self.assertNotIn("private-value", out.getvalue())
                        self.assertFalse((private / "out").exists())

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

        with socket_home() as tmp:
            h = Path(tmp).resolve()
            archive = h / "client with spaces.pyz"
            with ZipFile(archive, "w", strict_timestamps=False) as z:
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


class Versions(unittest.TestCase):
    def doctor(self, answers, *args):
        """Replace the version process. Return the exit code, output and probe setups."""
        setups = []

        def probe(setup, args, deadline):
            setups.append((setup, args))
            answer = answers[len(setups) - 1]
            if isinstance(answer, Exception):
                raise answer
            return answer

        roots = (Path("/runtime"), Path("/site"))
        out = io.StringIO()
        with patch.object(agent, "dependencies",
                          side_effect=lambda n, *_: (Path("/tool"), roots if n == "olympus" else ())), \
                patch.object(agent, "locate", return_value=Path("/codex")), \
                patch.object(host, "probe", side_effect=probe), \
                patch.object(host.tempfile, "TemporaryDirectory", private_temp), \
                patch.object(lab, "run", side_effect=AssertionError), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = agent.main(["doctor", *args, "--versions"])
        return code, out.getvalue(), setups

    def test_only_exact_builds_match(self):
        for name, good, bad in (
            ("agy", (b"1.6.2", b"1.6.3"), (b"1.6.4", b"1.6.30", b"agy 1.6.3")),
            ("claude", (b"2.1.311 (Claude Code)", b"2.1.352 (Claude Code)",
                        b"2.1.358 (Claude Code)"),
             (b"2.1.352", b"2.1.358", b"2.1.312 (Claude Code)", b"2.1.351 (Claude Code)",
              b"2.1.353 (Claude Code)", b"2.1.3520 (Claude Code)", b"2.1.352-beta.1 (Claude Code)",
              b"2.1.352 (Claude Code) extra")),
            ("codex", (b"codex-cli 0.177.4", b"codex-cli 0.180.0"),
             (b"0.180.0", b"codex-cli 0.180.0-alpha.1", b"codex-cli 0.180.1")),
            ("olympus", (b"0.16.0",), (b"0.16.1", b"")),
        ):
            for raw in good:
                self.assertIn(host.supported(name, raw).encode(), raw)
            for raw in bad:
                with self.subTest(name=name, raw=raw):
                    self.assertIsNone(host.supported(name, raw))

    def test_sessions_refuse_other_builds_before_sign_in(self):
        setup = (Path("/unused"), {}, [])
        for adapter, name, reason in ((mcp, "agy", "unsupported_version"),
                                      (mcp, "claude", "unsupported_version"),
                                      (rpc, "codex", "unsupported_codex"),
                                      (rpc, "olympus", "unsupported_codex")):
            s = session(name, lambda _: self.fail("dispatched"))
            with self.subTest(name=name), \
                    patch.object(adapter, "workspace", lambda *_: contextlib.nullcontext(setup)), \
                    patch.object(rpc, "locate", return_value=Path("/codex")), \
                    patch.object(adapter, "probe", return_value=b"9.9.9") as probe, \
                    patch.object(adapter, "Pipe", side_effect=AssertionError):
                with self.assertRaisesRegex(host.Stop, reason):
                    adapter.run(s, Path("/tool"), ())
                self.assertEqual(probe.call_args.args[1], ["--version"])
                self.assertFalse(s.meta["submitted"])

    def test_doctor_shows_installed_tested_and_candidate_builds(self):
        code, text, _ = self.doctor([b"2.1.311 (Claude Code)"], "claude")
        self.assertEqual(code, 0)
        self.assertIn("installed=2.1.311 tested", text)
        self.assertIn("No packet created", text)
        self.assertNotIn("lab demo", text)
        code, text, _ = self.doctor([b"codex-cli 0.180.0"], "codex")
        self.assertEqual(code, 0)
        self.assertIn("installed=0.180.0 candidate. Tested 0.177.4. Candidate 0.180.0.", text)
        code, text, _ = self.doctor([b"2.1.352 (Claude Code)"], "claude")
        self.assertEqual(code, 0)
        self.assertIn("installed=2.1.352 candidate. Tested 2.1.311. Candidate 2.1.352 or 2.1.358.",
                      text)
        for answer, message in ((b"1.7.0", "installed=1.7.0 unsupported"),
                                (b"invalid private-value", "unreadable_version"),
                                (host.Stop("native_eof"), "version_check_failed"),
                                (TimeoutError(), "version_check_timeout")):
            with self.subTest(answer=answer):
                code, text, _ = self.doctor([answer], "agy")
                self.assertEqual(code, 2)
                self.assertIn(message, text)
                self.assertIn("lab demo", text)
                self.assertNotIn("private-value", text)

    def passive(self, *args):
        """Run a command that may not start a process or look for a client."""
        out, err = io.StringIO(), io.StringIO()
        with patch.object(subprocess, "Popen", side_effect=AssertionError), \
                patch.object(socket, "socket", side_effect=AssertionError), \
                patch.object(agent, "dependencies", side_effect=AssertionError), \
                patch.object(agent, "installed", side_effect=AssertionError), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = agent.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_list_shows_every_accepted_build(self):
        code, text, _ = self.passive("list")
        self.assertEqual(code, 0)
        self.assertEqual(text.splitlines(), [
            "agy Tested 1.6.2. Candidate 1.6.3.",
            "claude Tested 2.1.311. Candidate 2.1.352 or 2.1.358.",
            "codex Tested 0.177.4. Candidate 0.180.0.",
            "olympus Tested 0.16.0.",
        ])
        for name in host.VERSIONS:
            self.assertFalse(set(host.TESTED[name]) & set(host.CANDIDATES.get(name, ())))

    def test_drift_compares_typed_versions_without_a_lookup(self):
        code, text, _ = self.passive("drift", "claude", "stable=2.1.352", "latest=2.1.358",
                                     "old=2.1.311")
        self.assertEqual(code, 0)
        self.assertEqual(text.splitlines(), [
            "claude stable=2.1.352 candidate", "claude latest=2.1.358 candidate",
            "claude old=2.1.311 tested", "claude Tested 2.1.311. Candidate 2.1.352 or 2.1.358.",
        ])
        code, text, _ = self.passive("drift", "codex", "latest=0.180.0")
        self.assertEqual((code, text.splitlines()[0]), (0, "codex latest=0.180.0 candidate"))
        # One listed channel never hides another that moved.
        for version in ("2.1.353", "2.1.359", "2.1.352-beta.1", "2.1.352+local", "2.1", "0.180.0"):
            with self.subTest(version=version):
                code, text, _ = self.passive("drift", "claude", "stable=2.1.352",
                                             "latest=" + version)
                self.assertEqual(code, 1)
                self.assertIn("claude stable=2.1.352 candidate\n", text)
                self.assertIn(f"claude latest={version} unsupported\n", text)
                self.assertIn("retested", text)

    def test_drift_rejects_malformed_or_repeated_channels(self):
        for channels in (["2.1.352"], ["stable="], ["=2.1.352"], ["stable=^2.1.352"],
                         ["stable=2.1.352 "], ["stable=2.1.352\n"], ["stable=2.1.x || 3"],
                         ["Stable=2.1.352"], ["stable=v2.1.352"],
                         ["stable=\N{ARABIC-INDIC DIGIT TWO}"],
                         ["stable=2.1.352", "stable=2.1.358"]):
            with self.subTest(channels=channels):
                code, out, err = self.passive("drift", "claude", *channels)
                self.assertEqual((code, out), (2, ""))
                self.assertIn("use_channel=version_once", err)

    def live(self, folder, *args, answer=None):
        """Run the live command with a fake version check. Record the order of each step."""
        steps = []

        def check(*_):
            steps.append("version")
            if isinstance(answer, Exception):
                raise answer
            return answer

        def start(*_, **__):
            steps.append("run")
            return dict(result=dict(runner="returned", capture_issues=[], permission="PERMIT"))

        out, err = io.StringIO(), io.StringIO()
        with patch.object(agent, "dependencies", return_value=(Path("/tool"), ())), \
                patch.object(agent, "installed", side_effect=check), \
                patch.object(agent, "run", side_effect=start), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = agent.main(["run", "claude", "git-clean", str(folder), *args])
        return code, out.getvalue(), err.getvalue(), steps

    def test_live_command_checks_the_build_before_using_the_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "packet"
            for answer, shown in ((("2.1.312", None), "installed=2.1.312 unsupported"),
                                  (host.Stop("unreadable_version"), "unknown unreadable_version"),
                                  (host.Stop("version_check_timeout"), "version_check_timeout")):
                with self.subTest(shown=shown):
                    code, out, err, steps = self.live(folder, answer=answer)
                    self.assertEqual((code, out, steps), (2, "", ["version"]))
                    for text in (shown, "Tested 2.1.311. Candidate 2.1.352 or 2.1.358.", "lab demo",
                                 "No task"):
                        self.assertIn(text, err)
                    self.assertFalse(folder.exists())
            for build in ("2.1.311", "2.1.352", "2.1.358"):
                code, out, err, steps = self.live(folder, answer=(build, build))
                self.assertEqual((code, steps), (0, ["version", "run"]))
                self.assertEqual(json.loads(out)["result"]["permission"], "PERMIT")
                self.assertIn(f"installed={build}", err)

    def test_local_mistakes_stop_before_the_version_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            new, used = root / "packet", root / "used"
            used.mkdir()
            for folder, args, reason in (
                (new, ["--timeout", "0"], "timeout_range"),
                (new, ["--model", "gpt-example"], "invalid_model"),
                (new, ["--executable", "claude"], "use_absolute_executable"),
                (used, [], "new directory"),
                (root / "absent/packet", [], "need_existing_parent_folder"),
            ):
                with self.subTest(reason=reason):
                    code, _, err, steps = self.live(folder, *args, answer=AssertionError())
                    self.assertEqual((code, steps), (2, []))
                    self.assertIn(reason, err)
            self.assertEqual([p.name for p in root.iterdir()], ["used"])
            self.assertEqual(list(used.iterdir()), [])

    @unittest.skipUnless(sys.platform == "darwin" and shutil.which("git"), "macOS sandbox required")
    def test_real_unsupported_executable_leaves_no_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "packet"
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                self.assertEqual(agent.main(["run", "claude", "git-clean", str(folder),
                                             "--executable", "/usr/bin/true"]), 2)
            self.assertIn("installed=unknown unreadable_version", err.getvalue())
            self.assertFalse(folder.exists())

    def test_olympus_checks_both_hermes_and_codex(self):
        for codex, expected in ((b"codex-cli 0.177.4", 0), (b"codex-cli 0.178.0", 2)):
            code, text, setups = self.doctor([b"0.16.0", codex], "olympus")
            self.assertEqual(code, expected)
            self.assertIn("olympus Hermes installed=0.16.0 tested", text)
            self.assertIn("olympus Codex installed=", text)
            self.assertEqual(setups[0][1][-2:], ["/runtime", "/site"])
            self.assertEqual(setups[1][1], ["--version"])

    @unittest.skipUnless(os.name == "posix", "POSIX paths")
    def test_version_check_has_no_network_or_sign_in_files(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "fixture", "ANTHROPIC_API_KEY": "fixture"}):
            _, _, setups = self.doctor([b"2.1.311 (Claude Code)"], "claude")
        (_, env, argv), args = setups[0]
        self.assertEqual(args, ["--version"])
        self.assertIn("(deny network*)", argv[-2])
        self.assertNotIn("fixture", str(env))
        self.assertNotIn("Keychains", str(argv))
        self.assertNotIn("auth.json", str(argv))

    @unittest.skipUnless(sys.platform == "darwin", "macOS sandbox required")
    def test_real_sandbox_runs_the_version_command(self):
        # echo prints the flag itself, which is a completed probe but not a version.
        with self.assertRaisesRegex(host.Stop, "unreadable_version"):
            host.installed("agy", Path("/bin/echo"))


@contextlib.contextmanager
def private_temp(**_):
    folder = tempfile.mkdtemp()
    try:
        yield folder
    finally:
        shutil.rmtree(folder)


if __name__ == "__main__":
    unittest.main()
