"""Run an external CLI without a shell: bounded output, timeout, cancellation, process-tree cleanup."""
import os
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from . import redact

# Only these variables reach the child. Credentials and API keys are deliberately absent.
ENV_ALLOW = (
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH",
    "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "TEMP", "TMP", "TMPDIR",
    "LANG", "LC_ALL", "LC_CTYPE", "TERM", "USERNAME", "USER", "LOGNAME", "SHELL",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
    "CLAUDE_CONFIG_DIR", "CODEX_HOME",  # locate the user's own subscription login; contain no secret value themselves
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY",
)
# Variables that would switch a host to API-key / third-party billing. Never passed; reported when set.
FORBIDDEN_ENV = (
    "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY",
    "OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY",
    "GOOGLE_APPLICATION_CREDENTIALS", "GITHUB_TOKEN", "GH_TOKEN",
)
BATCH_UNSAFE = set('%^&|<>"\'!;`\r\n\x00')


def build_child_env(parent=None):
    """Return (env, forbidden_names_present_in_parent). Values are never returned for forbidden names."""
    parent = os.environ if parent is None else parent
    upper = {k.upper(): v for k, v in parent.items()}
    env = {name: upper[name] for name in ENV_ALLOW if name in upper}
    present = sorted(name for name in FORBIDDEN_ENV if name in upper)
    return env, present


def resolve_executable(name):
    """Resolve a command name to a full path (needed for npm .cmd shims on Windows)."""
    return shutil.which(name)


def is_batch_shim(path):
    return os.name == "nt" and os.path.splitext(path)[1].lower() in (".cmd", ".bat")


def argv_is_batch_safe(argv):
    """cmd.exe re-parses arguments of .cmd/.bat files; refuse metacharacters instead of trying to quote them."""
    return all(not (set(arg) & BATCH_UNSAFE) for arg in argv)


@dataclass
class ProcessOutcome:
    exit_code: Optional[int] = None
    timed_out: bool = False
    cancelled: bool = False
    spawn_error: Optional[str] = None
    duration_ms: Optional[int] = None
    stdout: bytes = b""          # raw (bounded) output, kept in memory for parsing
    stderr: bytes = b""
    stdout_path: Optional[str] = None  # redacted copy on disk
    stderr_path: Optional[str] = None
    truncated: bool = False
    redactions: int = 0
    monitor_stop: Optional[str] = None  # why a monitor ended the run early (the child was killed)
    notes: list = field(default_factory=list)


def kill_tree(proc):
    """Terminate the child and its descendants. Returns True if a kill was attempted."""
    try:
        if os.name == "nt":
            taskkill = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "taskkill.exe")
            subprocess.run([taskkill, "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=15, shell=False)
        else:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return True
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass
        return False


def _pump(stream, raw, path, limit, state):
    """Copy a pipe into a bounded in-memory buffer and a redacted file, line by line."""
    with open(path, "wb") as out:
        while True:
            chunk = stream.readline(65536)
            if not chunk:
                break
            room = limit - len(raw)
            if room > 0:
                part = chunk[:room]
                raw.extend(part)
                if len(chunk) > room:
                    state["truncated"] = True
                cleaned, n = redact.redact_bytes(part)
                state["redactions"] += n
                out.write(cleaned)
            else:
                state["truncated"] = True  # keep draining so the child cannot block on a full pipe


def run_process(argv, cwd, env, stdin_bytes, timeout_s, stdout_path, stderr_path, max_bytes, cancel_event=None, monitor=None):
    """Execute argv (list, never a shell string). Always returns a ProcessOutcome; never raises for child failures."""
    outcome = ProcessOutcome(stdout_path=stdout_path, stderr_path=stderr_path)
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    started = time.monotonic()
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=cwd, env=env, shell=False, **kwargs)
    except (OSError, ValueError) as exc:
        outcome.spawn_error = "%s" % exc.__class__.__name__
        outcome.duration_ms = int((time.monotonic() - started) * 1000)
        return outcome
    out_raw, err_raw = bytearray(), bytearray()
    out_state = {"truncated": False, "redactions": 0}
    err_state = {"truncated": False, "redactions": 0}
    threads = [
        threading.Thread(target=_pump, args=(proc.stdout, out_raw, stdout_path, max_bytes, out_state), daemon=True),
        threading.Thread(target=_pump, args=(proc.stderr, err_raw, stderr_path, max_bytes, err_state), daemon=True),
    ]

    def feed():
        try:
            proc.stdin.write(stdin_bytes)
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            try:
                proc.stdin.close()
            except (BrokenPipeError, OSError, ValueError):
                pass

    threads.append(threading.Thread(target=feed, daemon=True))
    for t in threads:
        t.start()
    stop = None
    next_poll = time.monotonic() + 0.5
    while True:
        try:
            proc.wait(timeout=0.05)
            break
        except subprocess.TimeoutExpired:
            pass
        if monitor is not None and time.monotonic() >= next_poll:
            next_poll = time.monotonic() + 0.5
            reason = monitor(bytes(out_raw))  # a snapshot of what the child has written so far
            if reason:
                stop = "monitor"
                outcome.monitor_stop = reason
                break
        if cancel_event is not None and cancel_event.is_set():
            stop = "cancelled"
            break
        if time.monotonic() - started > timeout_s:
            stop = "timeout"
            break
    if stop:
        kill_tree(proc)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            outcome.notes.append("CHILD_DID_NOT_EXIT_AFTER_KILL")
        outcome.timed_out = stop == "timeout"
        outcome.cancelled = stop == "cancelled"
    elif os.name != "nt":
        try:  # clean up any stragglers left in the child's process group
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    for t in threads:
        t.join(timeout=5)
    if any(t.is_alive() for t in threads):
        outcome.notes.append("OUTPUT_PIPE_STILL_OPEN")
    for pipe in (proc.stdout, proc.stderr, proc.stdin):
        try:
            pipe.close()
        except (OSError, ValueError):
            pass
    outcome.exit_code = proc.returncode
    outcome.duration_ms = int((time.monotonic() - started) * 1000)
    outcome.stdout, outcome.stderr = bytes(out_raw), bytes(err_raw)
    outcome.truncated = out_state["truncated"] or err_state["truncated"]
    outcome.redactions = out_state["redactions"] + err_state["redactions"]
    return outcome
