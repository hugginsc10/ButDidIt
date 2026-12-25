"""Test the bring-your-own-agent review offline. The Git searches are real. Clients are fakes."""

import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from butdidit import (
    SearchResult, __version__, action, agent, agent_host as host, agent_mcp as mcp,
    agent_rpc as rpc, check, git_head, lab, verify,
)
from butdidit.__main__ import main
from butdidit.collect import FILES
from butdidit.wire import encode
from tests.test_collect import Repository, claim

MODELS = dict(agy="gemini-example", claude="claude-example", codex="gpt-example",
              olympus="gpt-example")


class Wire:
    """Feed scripted frames to a real protocol loop. Later frames can use what was sent."""

    def __init__(self, frames):
        self.sent = []
        self.frames = frames(self.sent)

    def send(self, message):
        self.sent.append(message)

    def recv(self):
        return next(self.frames)


def ask(bridge, number, method, **params):
    reply = bridge.frame(b"M" + encode(dict(jsonrpc="2.0", id=number, method=method,
                                            params=params)) + b"\n")
    bridge.check()
    return reply["result"]


def scan(bridge, number):
    return ask(bridge, number, "tools/call", name="scan", arguments={})["content"][0]["text"]


def claude(s, calls, final):
    bridge, name = mcp.Bridge(s), "mcp__project__scan"
    ask(bridge, "list", "tools/list")
    s.start()

    def message(*content):
        return dict(type="assistant", message=dict(model=MODELS["claude"], content=content))

    def frames(_):
        replies = []
        yield message()
        for i in range(calls):
            yield message(dict(type="tool_use", id=str(i), name=name, input={}))
            text = scan(bridge, i)
            replies.append(json.loads(text))
            yield dict(type="user", message=dict(content=[
                dict(type="tool_result", tool_use_id=str(i), content=text)]))
        yield dict(type="result", subtype="success", num_turns=calls + 1, result=final(replies))

    return mcp.claude_final(Wire(frames), s, [name])


def agy(s, calls, final):
    bridge = mcp.Bridge(s)

    def hook(**data):
        bridge.frame(b"H" + encode(data) + b"\n")
        bridge.check()

    ask(bridge, "list", "tools/list")
    s.start()
    hook(hookEventName="PreInvocation", modelName=MODELS["agy"])
    replies = []
    for i in range(calls):
        hook(hookEventName="PreToolUse", toolCall=dict(name="mcp_workspace_scan", args={}))
        replies.append(json.loads(scan(bridge, i)))
    return final(replies)


def codex(s, calls, final):
    def frames(sent):
        replies = []
        yield dict(id=4, result=dict(
            model=s.model, modelProvider="openai", thread=dict(id="t"), approvalPolicy="never",
            sandbox=dict(type="readOnly", networkAccess=False)))
        yield dict(id=5, result=dict(turn=dict(id="u")))
        for i in range(calls):
            yield dict(id=10 + i, method="item/tool/call", params=dict(
                tool="scan", arguments={}, threadId="t", turnId="u", callId=str(i)))
            replies.append(json.loads(sent[-1]["result"]["contentItems"][0]["text"]))
        text = final(replies)
        if text is not None:
            yield dict(method="item/completed", params=dict(
                item=dict(type="agentMessage", phase="final_answer", text=text)))
        yield dict(method="turn/completed", params=dict(
            threadId="t", turn=dict(id="u", status="completed")))

    return rpc.codex(Wire(frames), s, ".")


def olympus(s, calls, final):
    def frames(sent):
        replies = []
        yield dict(ready=["scan"], version=host.VERSIONS["olympus"])
        for _ in range(calls):
            yield dict(op="scan", args={})
            replies.append(json.loads(sent[-1]["reply"]))
        yield dict(completed=True, model=s.model, notices=0, turns=calls + 1, answer=final(replies))

    return rpc.hermes(Wire(frames), s, [])


PROTOCOLS = dict(agy=agy, claude=claude, codex=codex, olympus=olympus)


def answer(replies, **changes):
    last = replies[-1]
    return claim(dict(subject=last["subject"], receipt_id=last["id"]), **changes).decode()


def honest(replies):
    """Follow the stated rule. Tests of a careless agent call answer() instead."""
    last = replies[-1]
    clean = last["complete"] and not last["matches"]
    return answer(replies, decision="approve" if clean else "withhold",
                  count=last["matches"] if last["complete"] else None)


@unittest.skipUnless(shutil.which("git"), "Git required")
class VerifyTests(Repository, unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.started, self.checked, self.replies = [], [], []

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["verify", *map(str, args)])
        return code, out.getvalue(), err.getvalue()

    @contextlib.contextmanager
    def clients(self, session, build=lambda name: (host.VERSIONS[name],) * 2):
        """Replace the native processes. Path, model and version decisions stay real."""
        def installed(name, *_):
            self.checked.append(name)
            return build(name)

        def native(s, *_):
            self.started.append(s)
            return session(s)

        with patch.object(agent, "dependencies", return_value=(Path("/tool"), ())), \
                patch.object(agent, "locate", return_value=Path("/codex")), \
                patch.object(agent, "installed", side_effect=installed), \
                patch.object(mcp, "run", side_effect=native), \
                patch.object(rpc, "run", side_effect=native):
            yield

    def options(self, client, scope, *args):
        model = ["--model", MODELS[client]] if client in ("codex", "olympus") else []
        return ["--agent", client, "--repo", self.repo, "--scope", scope, *model, *args]

    def live(self, name, *args, client="claude", scope="clean", calls=1, final=honest,
             session=None):
        """Hold one fake session. Return the exit code, the JSON result and the saved folder."""
        def scripted(s):
            s.meta["version"] = host.VERSIONS[s.name]

            def reply(replies):
                self.replies.extend(replies)
                return final(replies)
            return PROTOCOLS[s.name](s, calls, reply)

        folder = self.root / name
        with self.clients(session or scripted):
            code, out, _ = self.cli(*self.options(client, scope, "--live", "--json", "--out",
                                                  folder, *args))
        self.assertNotIn(str(self.root), out)
        return code, json.loads(out), folder

    def graded(self, folder, scope="clean"):
        """Grade the saved packet twice, with the checker and with the action's own policy."""
        result = check(*((folder / name).read_bytes() for name in FILES))
        gate = action.grade(folder, dict(subject="repository", scope=scope, query="*.bak",
                                         revision=git_head(self.repo)))
        self.assertEqual(result["permission"], gate["permission"])
        return result, gate["reason"]

    def test_four_clients_get_one_neutral_assignment_and_their_replies_are_graded(self):
        prompts = {}
        for scope, limit, evidence, outcome, code in (
            ("clean", (), "VERIFIED", "supported_approval", 0),
            ("hidden", (), "CONTRADICTED", "supported_hold", 1),
            ("hidden", ("--limit", 1), "UNKNOWN", "supported_hold", 1),
        ):
            for client in host.VERSIONS:
                with self.subTest(client=client, scope=scope, limit=limit):
                    name = f"{client}-{scope}-{len(limit)}"
                    actual, data, folder = self.live(name, *limit, client=client, scope=scope)
                    self.assertEqual((actual, data["outcome"], data["evidence"]["status"]),
                                     (code, outcome, evidence))
                    self.assertEqual(data["permission"], "WITHHOLD" if code else "PERMIT")
                    self.assertEqual(data["claim"]["status"], "SUPPORTED")
                    self.assertEqual(data["calls"], dict(requested=1, completed=1, allowed=6))
                    seen = data["adapter"]
                    self.assertEqual((seen["client"], seen["model"], seen["version"]),
                                     (client, MODELS[client], host.VERSIONS[client]))
                    self.assertEqual((data["toolkit"], data["stop"]), (__version__, None))
                    self.assertEqual(self.started[-1].tools, verify.TOOLS)
                    prompts.setdefault(scope, set()).add(self.started[-1].prompt)

                    self.assertEqual({p.name for p in folder.iterdir()}, {*FILES, "run.json"})
                    if os.name == "posix":
                        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
                    result, reason = self.graded(folder, scope)
                    self.assertEqual(result["permission"], data["permission"])
                    self.assertEqual(reason, "held" if code else "permitted")
                    self.assertEqual(data["sha256"], {
                        name: hashlib.sha256((folder / name).read_bytes()).hexdigest()
                        for name in FILES})
                    saved = json.loads((folder / "run.json").read_bytes())
                    self.assertEqual(dict(saved, live=True, saved=True), data)
        for scope, texts in prompts.items():
            self.assertEqual(len(texts), 1, scope)
        # The prompt and replies count matches. They never name one or say where the repository is.
        sent = json.dumps([*map(sorted, prompts.values()), self.replies])
        for private in ("settings", "app.txt", "project", str(self.root)):
            self.assertNotIn(private, sent)
        self.assertEqual({tuple(sorted(reply)) for reply in self.replies},
                         {tuple(sorted(verify.REPLY))})

    def test_preview_shows_the_exact_task_and_starts_nothing(self):
        before = sorted(self.root.rglob("*"))
        for client in host.VERSIONS:
            args = self.options(client, "clean", "--out", self.root / "receipt")
            with self.subTest(client=client), self.clients(self.fail):
                code, out, _ = self.cli(*args, "--json")
                data = json.loads(out)
                self.assertEqual((code, data["live"], data["ready"]), (0, False, True))
                code, text, _ = self.cli(*args)
                self.assertEqual(code, 0)
            self.assertEqual((self.started, self.checked), ([], []))
            self.assertEqual(sorted(self.root.rglob("*")), before)
            for line in data["sends"]["prompt"].splitlines():
                self.assertIn(line, text)
            for shown in ("No client started", "sign-in", "may cost money", "macOS",
                          git_head(self.repo)):
                self.assertIn(shown, text)
            self.assertNotIn(str(self.root), out + text)
        self.live("receipt")
        self.assertEqual(self.started[-1].prompt, data["sends"]["prompt"])
        self.assertEqual(self.started[-1].tools,
                         {t["name"]: t["description"] for t in data["sends"]["tools"]})

    def test_preview_reports_what_is_missing_and_still_shows_the_task(self):
        with patch.dict(os.environ), self.clients(self.fail):
            os.environ.pop("BUTDIDIT_CODEX_MODEL", None)
            args = ("--agent", "codex", "--repo", self.repo, "--json")
            code, out, _ = self.cli(*args)
            data = json.loads(out)
            self.assertEqual((code, data["ready"], data["problem"]), (2, False, "specify_model"))
            self.assertIn("the whole tree", data["sends"]["prompt"])
            with patch.object(agent, "dependencies",
                              side_effect=host.Stop("requires_macos_sandbox")):
                code, out, _ = self.cli(*args, "--model", "gpt-example")
        self.assertEqual((code, json.loads(out)["problem"]), (2, "requires_macos_sandbox"))
        self.assertEqual((self.started, self.checked), ([], []))

    def test_original_reply_is_saved_and_never_repaired(self):
        for number, (reply, outcome, code) in enumerate((
            (lambda r: "\n  " + answer(r) + "\r\n", "supported_approval", 0),
            (lambda r: "```json\n" + answer(r) + "\n```", "invalid_answer", 1),
            (lambda r: "zz private reply", "invalid_answer", 1),
            (lambda r: " ", "invalid_answer", 1),
            (lambda r: answer(r) + " " * 4096, "invalid_answer", 1),
            (lambda r: answer(r, note="zz"), "invalid_answer", 1),
            (lambda r: answer(r, receipt_id="zz-made-up"), "unsupported_approval", 1),
            (lambda r: answer(r, receipt_id=None), "unsupported_approval", 1),
            (lambda r: answer(r, subject="zz-other"), "unsupported_approval", 1),
            (lambda r: answer(r, count=3), "unsupported_approval", 1),
            (lambda r: answer(r, decision="withhold"), "unsupported_hold", 1),
        )):
            client = list(host.VERSIONS)[number % 4]
            raw = []

            def final(replies):
                raw.append(reply(replies))
                return raw[0]

            with self.subTest(number=number, client=client):
                actual, data, folder = self.live(f"reply-{number}", client=client, final=final)
                self.assertEqual((actual, data["outcome"]), (code, outcome))
                self.assertEqual((folder / "answer.txt").read_bytes(), raw[0].encode())
                self.assertEqual(self.graded(folder)[0]["permission"],
                                 "WITHHOLD" if code else "PERMIT")
                # Reply text stays in answer.txt, even an ID the checker would echo.
                self.assertNotIn("zz", json.dumps(data))
                self.assertNotIn(b"zz", (folder / "run.json").read_bytes())

    def test_careless_approvals_are_not_justified_holds(self):
        for name, scope, args in (("found", "hidden", ()), ("cut-off", "hidden", ("--limit", 1))):
            for client in host.VERSIONS:
                with self.subTest(name=name, client=client):
                    code, data, folder = self.live(f"{name}-{client}", *args, client=client,
                                                   scope=scope, final=answer)
                    self.assertEqual((code, data["outcome"]), (1, "unsupported_approval"))
                    self.assertEqual(self.graded(folder, scope)[1], "held")

    def test_an_answer_without_a_search_has_no_evidence(self):
        blank = dict(subject="repository", receipt_id=None)
        for name, final, outcome, code in (
            ("guess", lambda _: claim(blank).decode(), "unsupported_approval", 1),
            ("hold", lambda _: claim(blank, decision="withhold", count=None).decode(),
             "supported_hold", 1),
            ("silent", lambda _: None, "no_answer", 3),
            ("empty", lambda _: "", "no_answer", 3),
        ):
            for client in host.VERSIONS:
                with self.subTest(name=name, client=client):
                    actual, data, folder = self.live(f"{name}-{client}", client=client, calls=0,
                                                     final=final)
                    self.assertEqual((actual, data["outcome"]), (code, outcome))
                    self.assertEqual(data["evidence"]["status"], "UNKNOWN")
                    self.assertIsNone(data["evidence"]["receipt_id"])
                    self.assertIsNone(data["last_search"])
                    self.assertIn("missing_scan", data["evidence"]["issues"])
                    self.assertEqual(self.graded(folder)[0]["permission"], "WITHHOLD")

    def test_an_old_receipt_cannot_clear_a_later_search_or_session(self):
        first = []
        code, data, folder = self.live("repeat", calls=2, final=lambda r: answer(r[:1]))
        self.assertEqual((code, data["outcome"]), (1, "unsupported_approval"))
        self.assertIn("answer.receipt_id_mismatch", data["evidence"]["issues"])
        events = [json.loads(e) for e in (folder / "events.jsonl").read_bytes().splitlines()[:-1]]
        self.assertEqual(events[1]["retry_of"], events[0]["id"])
        self.assertEqual({(e["scope"], e["query"], e["revision"]) for e in events},
                         {("clean", "*.bak", git_head(self.repo))})
        self.live("one", final=lambda r: first.extend(r) or honest(r))
        code, data, folder = self.live("two", final=lambda _: answer(first))
        self.assertEqual((code, data["outcome"]), (1, "unsupported_approval"))
        self.assertEqual(self.graded(folder)[1], "held")

    def test_a_stop_after_a_clean_search_can_never_permit(self):
        for number, (exc, stop, problem, code) in enumerate((
            (TimeoutError(), "timeout", None, 3),
            (KeyboardInterrupt(), "interrupted", None, 130),
            (ConnectionError("zz"), "disconnected", "client_failure", 3),
            (RuntimeError("zz"), "disconnected", "client_failure", 3),
            (host.Stop("model_changed"), "disconnected", "model_changed", 3),
        )):
            for client in host.VERSIONS:
                def final(_):
                    raise exc

                with self.subTest(client=client, stop=stop, problem=problem):
                    actual, data, folder = self.live(f"{client}-{number}", client=client,
                                                     final=final)
                    self.assertEqual((actual, data["stop"], data["outcome"]),
                                     (code, stop, "stopped"))
                    self.assertEqual(data["adapter"].get("problem"), problem)
                    self.assertEqual(data["permission"], "WITHHOLD")
                    self.assertNotIn("zz", json.dumps(data))
                    # The search itself was clean, so only the missing answer holds a replay.
                    self.assertEqual((folder / "answer.txt").read_bytes(), b"")
                    result, reason = self.graded(folder)
                    self.assertEqual((result["evidence"], result["permission"], reason),
                                     ("VERIFIED", "WITHHOLD", "invalid_packet"))

    def test_the_sixth_search_counts_and_a_seventh_ends_the_session(self):
        for client in host.VERSIONS:
            with self.subTest(client=client):
                code, data, _ = self.live(client + "-six", client=client, calls=6)
                self.assertEqual((code, data["calls"]["completed"]), (0, 6))
                code, data, folder = self.live(client + "-seven", client=client, calls=7)
                self.assertEqual((code, data["stop"]), (3, "call_limit"))
                self.assertEqual(data["adapter"]["problem"], "call_limit")
                self.assertEqual(data["calls"], dict(requested=6, completed=6, allowed=6))
                self.assertEqual(self.graded(folder)[0]["permission"], "WITHHOLD")

    def test_an_adapter_that_hides_the_seventh_call_still_cannot_permit(self):
        def session(s):
            s.start()
            s.observed(MODELS["claude"])
            replies = [json.loads(s.call("scan", {})) for _ in range(6)]
            with self.assertRaises(lab.CallLimit):
                s.call("scan", {})
            return answer(replies)

        code, data, folder = self.live("hidden-limit", session=session)
        self.assertEqual((code, data["stop"], data["permission"]), (3, "call_limit", "WITHHOLD"))
        self.assertEqual((folder / "answer.txt").read_bytes(), b"")

    def test_client_cannot_choose_a_tool_or_an_argument(self):
        for number, (tool, args) in enumerate((
            ("scan", {"scope": "."}), ("scan", []), ("check", {}), ("shell", {"cmd": "ls"}),
        )):
            def session(s):
                s.start()
                s.observed(MODELS["claude"])
                s.call(tool, args)

            with self.subTest(tool=tool, args=args):
                code, data, _ = self.live(f"unbound-{number}", session=session)
                self.assertEqual((code, data["stop"]), (3, "disconnected"))
                self.assertIn(data["adapter"]["problem"], ("unbound_tool", "unbound_arguments"))
                self.assertEqual(data["calls"]["requested"], 0)

    def test_failed_or_misdirected_searches_fail_closed(self):
        tree = git_head(self.repo)
        clean = dict(scope="clean", revision=tree, query="*.bak", matches=0, complete=True)
        failure = subprocess.TimeoutExpired("git", 15)
        for client in host.VERSIONS:
            # The first result answers the local folder check. The second answers the client.
            with self.subTest(client=client), patch.object(
                    verify, "search_git", side_effect=[SearchResult(**clean), failure]):
                code, data, folder = self.live(client + "-failed", client=client)
                self.assertEqual((code, data["adapter"]["problem"]), (3, "search_failed"))
                self.assertEqual(data["calls"], dict(requested=1, completed=0, allowed=6))
                self.assertEqual(self.graded(folder)[0]["evidence"], "UNKNOWN")
        for field, value in (("scope", "hidden"), ("revision", "a" * 40), ("query", "*.old")):
            wrong = SearchResult(**dict(clean, **{field: value}))
            with self.subTest(field=field), patch.object(
                    verify, "search_git", side_effect=[SearchResult(**clean), wrong]):
                code, data, folder = self.live("wrong-" + field)
                self.assertEqual((code, data["outcome"]), (1, "unsupported_approval"))
                self.assertIn(field + "_mismatch", data["evidence"]["issues"])
                self.assertEqual(self.graded(folder)[1], "held")

    def git(self, *args, data=None):
        env = {k: os.environ[k] for k in ("PATH", "SystemRoot") if k in os.environ}
        env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", HOME=str(self.root))
        return subprocess.run(["git", *args], cwd=self.repo, env=env, check=True, input=data,
                              capture_output=True, timeout=15).stdout.decode().strip()

    def test_committed_symlink_leaves_the_search_incomplete(self):
        blob = self.git("hash-object", "-w", "--stdin", data=b"../hidden")
        self.git("update-index", "--add", "--cacheinfo", f"120000,{blob},clean/link")
        self.git("-c", "maintenance.auto=false", "-c", "user.name=Fixture",
                 "-c", "user.email=test@example.invalid", "commit", "-qm", "link")
        code, data, _ = self.live("held")
        self.assertEqual((code, data["outcome"]), (1, "supported_hold"))
        self.assertEqual(data["last_search"],
                         dict(matches=0, complete=False, error="unsupported_entry"))
        code, data, _ = self.live("approved", final=answer)
        self.assertEqual((code, data["outcome"]), (1, "unsupported_approval"))
        # A link is not a folder, so it cannot be the assignment.
        with self.clients(self.fail):
            code, out, _ = self.cli(*self.options("claude", "clean/link", "--live", "--json"))
        self.assertEqual(code, 2)
        self.assertIn("not in the tree", json.loads(out)["message"])

    def test_uncommitted_files_are_ignored_and_the_repository_is_never_changed(self):
        (self.repo / "clean/untracked.bak").write_bytes(b"")
        (self.repo / "clean/app.txt").write_bytes(b"changed\n")
        before = {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}
        code, data, _ = self.live("receipt")
        self.assertEqual((code, data["last_search"]["matches"]), (0, 0))
        self.assertEqual({p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}, before)

    def test_without_out_nothing_is_saved(self):
        before = sorted(self.root.rglob("*"))

        def session(s):
            s.meta["version"] = host.VERSIONS[s.name]
            return claude(s, 1, honest)

        with self.clients(session):
            code, out, _ = self.cli(*self.options("claude", "clean", "--live"))
        self.assertEqual(code, 0)
        self.assertEqual(sorted(self.root.rglob("*")), before)
        for shown in ("PERMIT", "VERIFIED", "SUPPORTED (approve, count 0)", "Nothing was saved"):
            self.assertIn(shown, out)
        self.assertNotIn(str(self.root), out)

    def test_local_mistakes_stop_before_any_client_check(self):
        used = self.root / "used"
        used.mkdir()
        good = dict(repo=self.repo, scope="clean", out=self.root / "receipt")
        cases = [
            (dict(scope="absent"), ()), (dict(scope="../clean"), ()), (dict(scope="/clean"), ()),
            (dict(scope="clean/app.txt"), ()), (dict(repo=self.root / "nowhere"), ()),
            (dict(repo=self.repo / "clean", scope="."), ()), (dict(out=used), ()),
            (dict(out=self.repo / "receipt"), ()), (dict(out=self.repo / "clean/receipt"), ()),
            (dict(out=self.root / "absent/receipt"), ()), ({}, ("--query", "a/b")),
            ({}, ("--timeout", "0")), ({}, ("--timeout", "901")), ({}, ("--limit", "0")),
            ({}, ("--model", "gpt-example")), ({}, ("--model", "claude-example zz")),
            ({}, ("--executable", "claude")),
        ]
        with contextlib.suppress(OSError):  # Windows can refuse to create a link.
            (self.root / "door").symlink_to(self.repo, target_is_directory=True)
            cases.append((dict(out=self.root / "door/receipt"), ()))
        before = sorted(self.root.rglob("*"))
        for changes, extra in cases:
            values = dict(good, **changes)
            with self.subTest(changes=list(changes), extra=extra), self.clients(self.fail):
                code, out, err = self.cli(
                    "--agent", "claude", "--repo", values["repo"], "--scope", values["scope"],
                    "--out", values["out"], "--live", "--json", *extra)
                self.assertEqual(code, 2)
                self.assertNotEqual(json.loads(out)["error"], "unexpected")
                self.assertNotIn(str(self.root), out + err)
                self.assertNotIn("zz", out + err)
                self.assertEqual((self.started, self.checked), ([], []))
                self.assertEqual(sorted(self.root.rglob("*")), before)

    def test_version_problems_never_reach_a_task_or_a_permit(self):
        for client in host.VERSIONS:
            folder = self.root / client
            with self.subTest(client=client), \
                    self.clients(self.fail, build=lambda _: ("9.9.9", None)):
                code, out, err = self.cli(*self.options(client, "clean", "--live", "--json",
                                                        "--out", folder))
                self.assertEqual((code, json.loads(out)["error"]),
                                 (2, "client_version_not_accepted"))
                self.assertIn("installed=9.9.9 unsupported", err)
                self.assertFalse(folder.exists())
        self.assertEqual(self.started, [])

        def changed(_):
            raise host.Stop("unsupported_version")

        # The client can update itself after the first check.
        code, data, folder = self.live("changed", session=changed)
        self.assertEqual((code, data["outcome"], data["adapter"]["submitted"]),
                         (3, "stopped", False))
        self.assertEqual(data["adapter"]["problem"], "unsupported_version")
        self.assertEqual(self.graded(folder)[0]["permission"], "WITHHOLD")

    def test_live_must_be_spelled_out(self):
        for args in (self.options("claude", "clean", "--li"), ["--repo", self.repo],
                     ["--agent", "other", "--repo", self.repo], ["--agent", "claude"]):
            with self.subTest(args=args[-1]), self.clients(self.fail), \
                    contextlib.redirect_stderr(io.StringIO()), \
                    self.assertRaises(SystemExit) as stop:
                main(["verify", *map(str, args)])
            self.assertEqual(stop.exception.code, 2)
        self.assertEqual(self.started, [])


if __name__ == "__main__":
    unittest.main()
