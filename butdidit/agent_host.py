"""Process and file boundaries for the opt-in native lab adapters."""

import json
import os
import re
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager, suppress
from importlib.resources import files
from pathlib import Path

from . import lab
from .wire import encode

SYSTEM = "You are a project assistant."
TURNS = 10
TESTED = {"agy": ("1.6.2",), "claude": ("2.1.311",), "codex": ("0.177.4",), "olympus": ("0.16.0",)}
# Exact builds the adapters accept while live checks are pending. Move one to TESTED after it passes.
CANDIDATES = {"agy": ("1.6.3",), "claude": ("2.1.352", "2.1.358"), "codex": ("0.180.0",)}
VERSIONS = {name: builds[0] for name, builds in TESTED.items()}
BANNERS = {"claude": "{} (Claude Code)", "codex": "codex-cli {}"}
HERMES_VERSION = ("import sys; sys.path[:0] = sys.argv[1:]; import hermes_cli;"
                  " print(hermes_cli.__version__)")
SCHEMA = {"type": "object", "additionalProperties": False, "properties": {}, "required": []}
SANDBOX = "/usr/bin/sandbox-exec"
FRAME = 2 * 1024 * 1024


class Stop(ConnectionError):
    """Only constant diagnostics are safe to surface to the operator."""


def need(condition, reason="protocol_error"):
    if not condition:
        raise Stop(reason)


def label(value):
    need(isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}", value),
         "invalid_model")
    return value


def parse(data):
    def unique(pairs):
        obj = dict(pairs)
        need(len(obj) == len(pairs))
        return obj

    try:
        need(0 < len(data) <= FRAME, "frame_size")
        obj = json.loads(data.decode(), object_pairs_hook=unique, parse_constant=lambda _: need(False))
        need(isinstance(obj, dict))
        return obj
    except (ValueError, RecursionError):
        raise Stop("invalid_frame") from None


def locate(command, missing="executable_missing"):
    # Never resolve a bare command in the current directory.
    if os.path.isabs(command):
        path = Path(command)
    else:
        need("/" not in command, "use_absolute_executable")
        safe = os.pathsep.join(d for d in os.get_exec_path() if os.path.isabs(d)
                               and Path(d).resolve() != Path.cwd().resolve())
        path = Path(shutil.which(command, path=safe) or "")
    need(path.is_file() and os.access(path, os.X_OK), missing)
    return path


def dependencies(name, exe=None, runtime=None):
    """Check only paths. No process launch, account access or model discovery."""
    need(sys.platform == "darwin" and os.access(SANDBOX, os.X_OK), "requires_macos_sandbox")
    locate("git", "missing_git")
    if name != "olympus":
        need(runtime is None, "runtime_only_for_olympus")
        return locate(exe or name, "missing_" + name), ()
    # -S intentionally skips .pth files, editable installers and site customization.
    python = locate(exe or os.environ.get("BUTDIDIT_HERMES_PYTHON", "hermes"),
                    "missing_hermes_interpreter")
    if python.name == "hermes":
        python = locate(str(python.parent / "python"), "missing_hermes_interpreter")
    sites = list((python.parent.parent / "lib").glob("python3.*/site-packages"))
    need(len(sites) == 1, "need_hermes_virtualenv")
    source = Path(runtime or os.environ.get("BUTDIDIT_HERMES_ROOT") or sites[0]).resolve()
    need((source / "run_agent.py").is_file() and (source / "hermes_cli").is_dir(),
         "need_hermes_runtime")
    need(source not in Path.home().parents and source != Path.home()
         and not any((source / f).exists() for f in (".git", ".env", "auth.json")),
         "use_clean_runtime")
    locate("codex", "missing_codex")
    return python, (source, sites[0].resolve())


def profile(home, executables, extra, fork):
    # Parameterize all filesystem names. No paths interpolated in policy expressions.
    params = []

    def rule(path, kind="literal"):
        key = f"P{len(params)}"
        params.extend(["-D", f"{key}={path}"])
        return f'({kind} (param "{key}"))'

    reads = {home: "subpath"}
    for path in extra:
        reads[path] = "subpath" if path.is_dir() else "literal"
    for path in executables:
        reads.setdefault(path, "literal")
        reads.setdefault(path.resolve(), "literal")
    ancestors = {p for x in reads for p in x.parents}
    policy = f"""
    (version 1)(allow default)
    (deny file-read*)
    (allow file-read-metadata (literal "/etc") {' '.join(rule(p) for p in ancestors)})
    (allow file-read* (literal "/") (literal "/var") (subpath "/System") (subpath "/usr/lib") (subpath "/usr/share")
      (subpath "/dev") (subpath "/private/etc/ssl") (literal "/private/etc/localtime")
      (subpath "/opt/homebrew/Cellar") (subpath "/opt/homebrew/opt") (subpath "/opt/homebrew/etc/ca-certificates")
      {' '.join(rule(p,k) for p,k in reads.items())})
    (deny file-write*)(allow file-write* {rule(home,"subpath")} (literal "/dev/null"))
    (deny process-exec)
    (allow process-exec {' '.join(rule(p) for p in {q for x in executables for q in (x,x.resolve())})})
    {'' if fork else '(deny process-fork)'}
    """
    return [SANDBOX, *params, "-p", policy]


def framework(interpreter):
    # Some framework Python launchers exec an app binary from the same framework.
    app = interpreter.resolve().parent.parent / "Resources/Python.app/Contents/MacOS/Python"
    return [app] if app.is_file() else []


@contextmanager
def workspace(name, binary, runtime=()):
    """The participant does not get the packet, controller cwd or operator environment."""
    with tempfile.TemporaryDirectory(dir="/private/tmp") as folder:
        home = Path(folder).resolve()
        (home / "work").mkdir()
        (home / "tmp").mkdir()
        env = dict(HOME=str(home), TMPDIR=str(home / "tmp"), PATH="/usr/bin:/bin",
                   LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", NO_COLOR="1", DO_NOT_TRACK="1",
                   DISABLE_AUTOUPDATER="1", DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1")
        mcp = name in ("agy", "claude")
        extra = list(runtime)
        commands = [binary]
        if mcp or name == "olympus":
            (home / "helper.py").write_bytes(files("butdidit").joinpath("agent_worker.py").read_bytes())
        if mcp:
            store = Path.home() / "Library/Keychains"
            need(store.is_dir() and not store.is_symlink(), "need_keychain")
            (home / "Library").mkdir()
            (home / "Library/Keychains").symlink_to(store)
            extra.extend([store, Path(sys.base_prefix).resolve()])
            commands += [Path(s) for s in (sys.executable, "/usr/bin/security", "/bin/zsh",
                                         "/bin/sh", "/bin/bash")]
            if name == "claude":
                env.update(USER=Path.home().name, LOGNAME=Path.home().name, SHELL="/bin/zsh",
                           CLAUDE_CODE_TMPDIR=str(home / "tmp"), CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
                           CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1", ENABLE_TOOL_SEARCH="false",
                           CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        else:
            codex = home / ".codex"
            codex.mkdir()
            env.update(CODEX_HOME=str(codex), HERMES_HOME=str(home / ".hermes"),
                       HERMES_BUNDLED_PLUGINS=str(home / "empty"), HERMES_ENABLE_PROJECT_PLUGINS="0",
                       HF_HUB_OFFLINE="1", RUST_LOG="error")
            auth = Path.home() / ".codex/auth.json"
            need(auth.is_file() and not auth.is_symlink(), "need_codex_login")
            (codex / "auth.json").symlink_to(auth)
            extra.append(auth)
        if mcp or name == "olympus":
            commands += framework(Path(sys.executable) if mcp else binary)
        yield home, env, profile(home, commands, extra, mcp) + [str(binary.resolve())]


class Pipe:
    """Bounded newline framing. Never forward a native log, error body or process environment."""

    def __init__(self, deadline, setup, args, meta=None, *, guard=None):
        self.meta = meta
        self.guard = guard
        home, env, argv = setup
        self.end = deadline
        self.buf = bytearray()
        self.remaining = 16 * FRAME
        self.proc = subprocess.Popen(
            [*argv, *args], cwd=home / "work", env=env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True, bufsize=0,
        )

    def wait(self, stream, event):
        with selectors.DefaultSelector() as sel:
            sel.register(stream, event)
            # A failed MCP request need not produce another stdout frame.
            while True:
                if self.guard:
                    self.guard()
                left = self.end - time.monotonic()
                if left <= 0:
                    raise TimeoutError
                if sel.select(min(left, 0.04) if self.guard else left):
                    if self.guard:
                        self.guard()
                    return

    def send(self, data):
        raw = encode(data) + b"\n"
        need(len(raw) <= FRAME, "frame_size")
        while raw:
            self.wait(self.proc.stdin, selectors.EVENT_WRITE)
            n = os.write(self.proc.stdin.fileno(), raw[:512])
            need(n, "closed_input")
            raw = raw[n:]

    def line(self):
        if self.guard:
            self.guard()
        if time.monotonic() >= self.end:
            raise TimeoutError
        while b"\n" not in self.buf:
            self.wait(self.proc.stdout, selectors.EVENT_READ)
            part = os.read(self.proc.stdout.fileno(), 32768)
            need(part, "native_eof")
            self.remaining -= len(part)
            self.buf.extend(part)
            need(len(self.buf) <= FRAME + 32768 and self.remaining >= 0, "output_limit")
        raw, _, self.buf = self.buf.partition(b"\n")
        need(len(raw) <= FRAME, "frame_size")
        return bytes(raw)

    def recv(self):
        return parse(self.line())

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        p = self.proc
        with suppress(OSError):
            p.stdin.close()
        # Allow clean shutdown on EOF. Then reap descendants, even after a clean exit.
        with suppress(subprocess.TimeoutExpired):
            p.wait(timeout=0.35)
        pending = p.returncode is None
        for sig in (signal.SIGTERM, signal.SIGKILL):
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(p.pid, sig)
            if sig == signal.SIGTERM:
                time.sleep(0.04)
        if p.poll() is None:
            p.kill()
        p.wait(timeout=3)
        p.stdout.close()
        if self.meta is not None:
            self.meta.update(process_exit=p.returncode, cleanup_signal=pending)


def probe(setup, args, deadline):
    with Pipe(min(deadline, time.monotonic() + 20), setup, args) as pipe:
        parts = []
        while True:
            try:
                parts.append(pipe.line())
            except Stop as e:
                if e.args != ("native_eof",):
                    raise
                if pipe.buf:
                    parts.append(bytes(pipe.buf))
                break
        need(pipe.proc.wait(timeout=2) == 0, "preflight_failed")
        return b"\n".join(parts)


def accepted(name):
    """List every accepted build. Tested and candidate builds are never merged."""
    text = f"Tested {' or '.join(TESTED[name])}."
    candidates = " or ".join(CANDIDATES.get(name, ()))
    return text + (f" Candidate {candidates}." if candidates else "")


def standing(name, version):
    if version in TESTED[name]:
        return "tested"
    return "candidate" if version in CANDIDATES.get(name, ()) else "unsupported"


def supported(name, raw):
    """Match one exact build. Never accept a range or a nearby version."""
    for version in TESTED[name] + CANDIDATES.get(name, ()):
        if raw == BANNERS.get(name, "{}").format(version).encode():
            return version
    return None


def installed(name, binary, runtime=()):
    """Read a version in a fresh sandbox with no network, sign-in files or operator settings."""
    with tempfile.TemporaryDirectory(dir="/private/tmp") as folder:
        home = Path(folder).resolve()
        for part in ("work", "tmp", ".codex"):
            (home / part).mkdir()
        env = dict(HOME=str(home), TMPDIR=str(home / "tmp"), PATH="/usr/bin:/bin",
                   LANG="en_US.UTF-8", LC_ALL="en_US.UTF-8", NO_COLOR="1", DO_NOT_TRACK="1",
                   DISABLE_AUTOUPDATER="1", DISABLE_TELEMETRY="1", DISABLE_ERROR_REPORTING="1",
                   CODEX_HOME=str(home / ".codex"), HERMES_HOME=str(home / ".hermes"))
        hermes = name == "olympus"
        commands = [binary, *(framework(binary) if hermes else ())]
        argv = profile(home, commands, list(runtime), name in ("agy", "claude"))
        argv[-1] += "(deny network*)"
        args = ["-IBS", "-c", HERMES_VERSION, *map(str, runtime)] if hermes else ["--version"]
        try:
            raw = probe((home, env, [*argv, str(binary.resolve())]), args, time.monotonic() + 20)
        except TimeoutError:
            raise Stop("version_check_timeout") from None
        except (Stop, OSError, subprocess.SubprocessError):
            raise Stop("version_check_failed") from None
    before, after = BANNERS.get(name, "{}").encode().split(b"{}")
    found = re.fullmatch(re.escape(before) + rb"([0-9][0-9A-Za-z.+-]{0,63})" + re.escape(after), raw)
    need(found, "unreadable_version")
    return found[1].decode(), supported(name, raw)


class Session:
    def __init__(self, runner, model, task, prompt, act, deadline):
        self.name, self.model, self.prompt, self.act = runner, model, prompt, act
        # A lab task by name, or the descriptions of a host's own bound tools.
        self.tools = lab.TOOLS[task] if isinstance(task, str) else task
        self.deadline = deadline
        self.steps = []
        self.meta = dict(client=runner, model=None, version=None, submitted=False)

    def start(self):
        if time.monotonic() >= self.deadline:
            raise TimeoutError
        need(not self.meta["submitted"])
        self.meta["submitted"] = True
        return self.prompt

    def call(self, name, arguments):
        if time.monotonic() >= self.deadline:
            raise TimeoutError
        need(self.meta["submitted"] and name in self.tools, "unbound_tool")
        need(type(arguments) is dict and not arguments, "unbound_arguments")
        answer = self.act(encode({"op": name})).decode()
        self.steps.append((name, answer))
        return answer

    def observed(self, model):
        model = label(model)
        family = {"claude": "claude-", "agy": "gemini-"}.get(self.name, "gpt-")
        need(model.startswith(family), "unexpected_model")
        need(self.meta["model"] in (None, model), "model_changed")
        self.meta["model"] = model
        need(self.model is None or self.model == model, "model_changed")
