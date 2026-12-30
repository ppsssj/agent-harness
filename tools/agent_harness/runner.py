"""Independent verification runner: runs the project's verification commands itself and writes the evidence.

Commands come only from an APPROVED, digest-pinned project profile (`commands.verify`); an agent can neither add a command
nor change one. Each command runs without a shell, in a directory inside the project, with a timeout and a minimal
environment. The runner, not any model, decides pass or fail from the exit code and the parsed output, and writes the
evidence files (logs, run records, test results, SHA-256 hashes) and an `ah.evidence.v1` bundle bound to the run id and
commit it was given. The Evidence Verifier is run separately on that bundle.

Standard library only. Output goes to a directory OUTSIDE the project; the caller must keep it outside any agent-writable path.
"""
import hashlib
import json
import os
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal

from .hosts import process, redact
from .jsonutil import InputError

ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
MAX_OUTPUT_BYTES = 8 * 1024 * 1024
PARSERS = ("exit-code", "unittest", "vitest", "mocha")
PRODUCES = ("test-results", "check")
STATUSES = ("PASS", "FAIL", "NOT_RUN")


class RunnerError(Exception):
    """The runner refused to start (invalid profile or command, unsafe directory). Nothing was executed."""

    def __init__(self, code, message):
        super().__init__("%s: %s" % (code, message))
        self.code = code


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- profile commands
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_CONTROL_NAMES = {"\x07": "BEL (from \\a)", "\x08": "BACKSPACE (from \\b)", "\t": "TAB (from \\t)", "\n": "LF (from \\n)", "\r": "CR (from \\r)",
                  "\x0b": "VT (from \\v)", "\x0c": "FF (from \\f)", "\x00": "NUL"}


def control_characters(text):
    """Distinct control characters found in text, named (for example 'BEL (from \\a)'), in order of appearance."""
    out = []
    for ch in _CONTROL.findall(text):
        name = _CONTROL_NAMES.get(ch, "U+%04X" % ord(ch))
        if name not in out:
            out.append(name)
    return out


def show_control(text):
    """The text with every control character made visible, so that an error message can be read."""
    return _CONTROL.sub(lambda m: "<0x%02X>" % ord(m.group(0)), text)[:200]


def validate_commands(commands):
    """Strict validation of profile.commands. Returns the list of command dicts (empty if none are declared)."""
    if commands is None:
        return []
    if not isinstance(commands, dict) or set(commands) - {"notes", "allowedExecutables", "verify", "fix", "failFast"}:
        raise InputError("commands may only contain notes, allowedExecutables, verify, fix, failFast")
    if type(commands.get("failFast", False)) is not bool:
        raise InputError("commands.failFast must be a boolean")
    validate_fixers(commands)
    verify = commands.get("verify", [])
    if not verify:
        return []
    allowed = commands.get("allowedExecutables")
    if not isinstance(allowed, list) or not allowed or not all(isinstance(a, str) and re.match(r"^[A-Za-z0-9._-]+$", a) for a in allowed):
        raise InputError("commands.allowedExecutables must list bare executable names (no paths)")
    seen, out = set(), []
    for i, cmd in enumerate(verify):
        where = "commands.verify[%d]" % i
        if not isinstance(cmd, dict):
            raise InputError("%s must be an object" % where)
        extra = set(cmd) - {"id", "argv", "cwd", "timeoutSeconds", "produces", "parser", "heavy", "platforms"}
        missing = [k for k in ("id", "argv", "produces") if k not in cmd]
        if extra or missing:
            raise InputError("%s: unknown %s, missing %s" % (where, sorted(extra), missing))
        if not isinstance(cmd["id"], str) or not ID_RE.match(cmd["id"]) or cmd["id"] in seen:
            raise InputError("%s.id must be a unique identifier" % where)
        seen.add(cmd["id"])
        argv = cmd["argv"]
        if (not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a for a in argv)):
            raise InputError("%s.argv must be a non-empty list of non-empty strings" % where)
        for position, arg in enumerate(argv):
            found = control_characters(arg)
            if found:
                raise InputError("%s.argv[%d] contains control character(s) %s (CONTROL_CHARACTER_IN_ARGV): %s. A backslash escape such as \\a, \\b, \\t or \\n in a "
                                 "Windows path written in a script or a JSON file becomes one of these before any program runs; use forward slashes or escape the backslash"
                                 % (where, position, ", ".join(found), show_control(arg)))
        if argv[0] not in allowed:
            raise InputError("%s.argv[0] '%s' is not in commands.allowedExecutables" % (where, argv[0]))
        cwd = cmd.get("cwd", ".")
        if isinstance(cwd, str) and control_characters(cwd):
            raise InputError("%s.cwd contains control character(s) (CONTROL_CHARACTER_IN_CWD): %s" % (where, show_control(cwd)))
        parts = str(cwd).replace(chr(92), "/").split("/") if isinstance(cwd, str) else [".."]
        if not isinstance(cwd, str) or cwd.startswith(("/", chr(92))) or ":" in cwd or ".." in parts:
            raise InputError("%s.cwd must be a relative path inside the project" % where)
        timeout = cmd.get("timeoutSeconds", 120)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float, Decimal)) or not 1 <= float(timeout) <= 3600:
            raise InputError("%s.timeoutSeconds must be between 1 and 3600" % where)
        if cmd["produces"] not in PRODUCES or cmd.get("parser", "exit-code") not in PARSERS:
            raise InputError("%s: produces must be one of %s and parser one of %s" % (where, PRODUCES, PARSERS))
        if cmd["produces"] == "test-results" and cmd.get("parser", "exit-code") == "exit-code":
            raise InputError("%s: test-results need a parser that counts tests" % where)
        if "heavy" in cmd and type(cmd["heavy"]) is not bool:
            raise InputError("%s.heavy must be a boolean" % where)
        plats = cmd.get("platforms")
        if plats is not None and (not isinstance(plats, list) or not plats or not all(p in ("win32", "linux", "darwin") for p in plats)):
            raise InputError("%s.platforms must be a list of win32, linux, darwin" % where)
        out.append(dict(cmd, cwd=cwd, timeoutSeconds=float(timeout), parser=cmd.get("parser", "exit-code"), heavy=bool(cmd.get("heavy", False))))
    return out


# --------------------------------------------------------------------- output parsers
FILES_TOKEN = "{files}"
SAFE_FILE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._@+/-]{0,255}$")


def validate_fixers(commands):
    """Validate commands.fix: deterministic programs (formatters) the controller runs on the files an implementer changed.

    Each argv must contain the token {files} exactly once as a whole element; it is replaced by the changed, validated
    file paths. A fixer is never evidence: the verification commands still decide everything.
    """
    if not isinstance(commands, dict):
        return []
    fix = commands.get("fix", [])
    if not fix:
        return []
    allowed = commands.get("allowedExecutables")
    if not isinstance(allowed, list) or not allowed:
        raise InputError("commands.allowedExecutables is required for commands.fix")
    seen, out = set(), []
    verify_ids = {c.get("id") for c in commands.get("verify", []) if isinstance(c, dict)}
    for i, cmd in enumerate(fix):
        where = "commands.fix[%d]" % i
        if not isinstance(cmd, dict) or set(cmd) - {"id", "argv", "cwd", "timeoutSeconds", "platforms"} or "id" not in cmd or "argv" not in cmd:
            raise InputError("%s must be an object with id and argv (and optionally cwd, timeoutSeconds, platforms)" % where)
        if not isinstance(cmd["id"], str) or not ID_RE.match(cmd["id"]) or cmd["id"] in seen or cmd["id"] in verify_ids:
            raise InputError("%s.id must be a unique identifier, also distinct from the verify ids" % where)
        seen.add(cmd["id"])
        argv = cmd["argv"]
        if (not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a and not control_characters(a) for a in argv)
                or argv[0] not in allowed or argv.count(FILES_TOKEN) != 1 or argv[0] == FILES_TOKEN):
            raise InputError("%s.argv must start with an allowed executable and contain %s exactly once" % (where, FILES_TOKEN))
        cwd = cmd.get("cwd", ".")
        parts = str(cwd).replace(chr(92), "/").split("/") if isinstance(cwd, str) else [".."]
        if not isinstance(cwd, str) or cwd.startswith(("/", chr(92))) or ":" in cwd or ".." in parts:
            raise InputError("%s.cwd must be a relative path inside the project" % where)
        timeout = cmd.get("timeoutSeconds", 120)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float, Decimal)) or not 1 <= float(timeout) <= 3600:
            raise InputError("%s.timeoutSeconds must be between 1 and 3600" % where)
        plats = cmd.get("platforms")
        if plats is not None and (not isinstance(plats, list) or not plats or not all(p in ("win32", "linux", "darwin") for p in plats)):
            raise InputError("%s.platforms must be a list of win32, linux, darwin" % where)
        out.append(dict(cmd, cwd=cwd, timeoutSeconds=float(timeout)))
    return out


def run_fixer(fixer, project_root, files, out_dir, *, cancel_event=None, time_budget_s=None, platform=None, parent_env=None):
    """Run one fixer on `files` (relative posix paths, validated here). Returns a record; never raises for child failures."""
    platform = platform or sys.platform
    root = os.path.realpath(project_root)
    record = {"id": fixer["id"], "status": "NOT_RUN", "reasons": [], "exitCode": None, "files": 0, "durationMs": 0}
    if fixer.get("platforms") and not any(platform.startswith(p) for p in fixer["platforms"]):
        record["reasons"] = ["PLATFORM_UNAVAILABLE"]
        return record
    clean = []
    for rel in files:
        full = os.path.realpath(os.path.join(root, *rel.split("/"))) if isinstance(rel, str) else None
        if not isinstance(rel, str) or not SAFE_FILE.match(rel) or ".." in rel.split("/") or not full or not inside(full, root) or not os.path.isfile(full):
            continue
        clean.append(rel)
    if not clean:
        record["reasons"] = ["NO_FILES"]
        return record
    cwd = os.path.realpath(os.path.join(root, *fixer["cwd"].replace(chr(92), "/").split("/")))
    if not inside(cwd, root) or not os.path.isdir(cwd):
        raise RunnerError("CWD_OUTSIDE_PROJECT", "fixer '%s' working directory is not a directory inside the project" % fixer["id"])
    exe = resolve_executable(fixer["argv"][0])
    if not exe:
        record["reasons"] = ["EXECUTABLE_NOT_FOUND"]
        return record
    argv = [exe]
    for a in fixer["argv"][1:]:
        argv.extend(clean if a == FILES_TOKEN else [a])
    if process.is_batch_shim(exe) and not process.argv_is_batch_safe(argv):
        raise RunnerError("UNSAFE_ARGUMENTS", "fixer '%s' has characters that cmd.exe would re-interpret" % fixer["id"])
    os.makedirs(out_dir, exist_ok=False)
    env, _ = process.build_child_env(parent_env)
    timeout = fixer["timeoutSeconds"] if time_budget_s is None else max(1.0, min(fixer["timeoutSeconds"], time_budget_s))
    t0 = time.time()
    outcome = process.run_process(argv, cwd, env, b"", timeout, os.path.join(out_dir, fixer["id"] + ".stdout.log"),
                                  os.path.join(out_dir, fixer["id"] + ".stderr.log"), MAX_OUTPUT_BYTES, cancel_event)
    if outcome.cancelled:
        raise Cancelled()
    ok = outcome.exit_code == 0 and not outcome.timed_out
    record.update(status="OK" if ok else "FAILED", exitCode=outcome.exit_code, files=len(clean), durationMs=int((time.time() - t0) * 1000),
                  reasons=[] if ok else (["TIMEOUT"] if outcome.timed_out else ["NONZERO_EXIT"]), fileList=clean)
    return record


_FAIL_LINE = re.compile(r"(\berror\b|\bFAIL(?:ED)?\b|\[warn\]|\bAssertionError\b|\u00d7|\u2717|\bTS\d{4,5}\b)", re.I)


_PATH_ONLY = re.compile(r"^(?:[A-Za-z]:)?[\\/A-Za-z0-9_.@+-]+\.[A-Za-z0-9]+$")
_ESLINT_LINE = re.compile(r"^\s+(\d+):(\d+)\s+(?:error|warning)\s+(.*)$")
_TSC_LINE = re.compile(r"^(?P<p>[A-Za-z0-9_./\\:@+-]+?\.[A-Za-z0-9]+)\((?P<l>\d+),(?P<c>\d+)\):\s*(?:error|warning)\s+(?P<m>.*)$")
_COLON_LINE = re.compile(r"(?P<p>[A-Za-z0-9_./\\@+-]+?\.[A-Za-z0-9]+):(?P<l>\d+):(?P<c>\d+)(?:\s+(?P<m>.*))?$")
_PRETTIER_WARN = re.compile(r"^\[warn\]\s+(?P<p>\S+\.[A-Za-z0-9]+)\s*$")


def classify_failure(lines):
    """A coarse, deterministic class for a failed check from its own output: STYLE, LINT, TYPE, TEST or UNKNOWN. A label for routing, never a verdict."""
    text = chr(10).join(lines)
    if _PRETTIER_WARN.search(text) or any(_PRETTIER_WARN.match(ln) for ln in lines) or "Code style issues found" in text:
        return "STYLE"
    if re.search(r"\bTS\d{4,5}\b", text):
        return "TYPE"
    if any(_ESLINT_LINE.match(ln) for ln in lines) or re.search(r"\berror\s+.*\b[a-z-]+/[a-z-]+\b|\bno-[a-z-]+\b", text):
        return "LINT"
    if re.search(r"\bAssertionError\b|\bFAIL\b|×|expected .* to ", text):
        return "TEST"
    return "UNKNOWN"


def failure_locations(lines):
    """(path, line, message) triples that a check printed, for the common formats: ESLint stylish, tsc, `path:line:col`, Prettier warnings (whole file: line 0)."""
    found, current = [], None
    for ln in lines:
        m = _TSC_LINE.match(ln.strip())
        if m:
            found.append((m.group("p").replace(chr(92), "/"), int(m.group("l")), m.group("m")[:160]))
            continue
        m = _PRETTIER_WARN.match(ln.strip())
        if m:
            found.append((m.group("p").replace(chr(92), "/"), 0, "formatting"))
            continue
        if _PATH_ONLY.match(ln.strip()):
            current = ln.strip().replace(chr(92), "/")
            continue
        m = _ESLINT_LINE.match(ln)
        if m and current:
            found.append((current, int(m.group(1)), m.group(3)[:160]))
            continue
        m = _COLON_LINE.search(ln.strip())
        if m:
            found.append((m.group("p").replace(chr(92), "/"), int(m.group("l")), (m.group("m") or "")[:160]))
    return found


def summarize_failure(result, evidence_dir, max_lines=12, max_line_chars=200, max_chars=2400):
    """Structured retry feedback for one non-passing check: its code-decided facts plus a few error lines from its own logs.

    The logs are tool output (data); the caller must label the text as such. Only lines that look like errors are kept
    (never the whole log); when none match, the last lines are used. Nothing here decides pass or fail.
    """
    lines, raw_lines = [], []  # raw_lines keep their indentation: some formats (ESLint) are recognised by it
    for stream in ("stdout", "stderr"):
        path = os.path.join(evidence_dir, "%s.%s.log" % (result["id"], stream))
        try:
            with open(path, "rb") as handle:
                text = _ANSI.sub("", handle.read().decode("utf-8", "replace"))
        except OSError:
            continue
        lines += [ln.strip()[:max_line_chars] for ln in text.splitlines() if ln.strip()]
        raw_lines += [ln.rstrip() for ln in text.splitlines() if ln.strip()]
    picked = [ln for ln in lines if _FAIL_LINE.search(ln)][:max_lines] or lines[-min(max_lines, 6):]
    out, used = [], 0
    for ln in picked:
        if used + len(ln) > max_chars:
            break
        out.append(ln)
        used += len(ln)
    return {"id": result["id"], "status": result["status"], "reasons": list(result.get("reasons") or []), "exitCode": result.get("exitCode"),
            "parsed": result.get("parsed"), "lines": out, "class": classify_failure(raw_lines), "locations": failure_locations(raw_lines)[:40]}


_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


def parse_unittest(text):
    """Counts from Python unittest's summary ('Ran N tests', then OK or FAILED (...)). None when no summary is found."""
    ran = re.search(r"^Ran (\d+) tests? in ", text, re.M)
    if not ran:
        return None
    total = int(ran.group(1))
    if total == 0:  # Python 3.12 prints "NO TESTS RAN" instead of OK; either way nothing was executed
        return {"total": 0, "failed": 0, "skipped": 0, "passed": 0}
    tail = re.findall(r"^(OK|FAILED)(?: \((.*?)\))?\s*$", text, re.M)
    if not tail:
        return None
    verdict, detail = tail[-1]
    fields = {k.strip(): int(v) for k, v in re.findall(r"([a-z ]+)=(\d+)", detail or "")}
    failed = fields.get("failures", 0) + fields.get("errors", 0) + fields.get("unexpected successes", 0)
    skipped = fields.get("skipped", 0)
    if verdict == "FAILED" and failed == 0:
        failed = 1
    return {"total": total, "failed": failed, "skipped": skipped, "passed": max(total - failed - skipped, 0)}


def parse_vitest(text):
    text = _ANSI.sub("", text)
    m = re.search(r"^\s*Tests\s+(.*?)\s*\((\d+)\)\s*$", text, re.M)
    if not m:
        return None
    parts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|todo)", m.group(1))}
    return {"total": int(m.group(2)), "failed": parts.get("failed", 0), "skipped": parts.get("skipped", 0) + parts.get("todo", 0), "passed": parts.get("passed", 0)}


def parse_mocha(text):
    """Counts from Mocha's closing summary ('N passing', optional 'N pending' and 'N failing'). None when there is no 'passing' or 'failing' line.

    A host that printed nothing of the kind (for example the test instance never started) therefore yields no counts, never zero failures.
    """
    text = _ANSI.sub("", text)
    counts = {}
    for number, word in re.findall(r"^\s*(\d+) (passing|failing|pending)\b", text, re.M):
        counts[word] = counts.get(word, 0) + int(number)
    if "passing" not in counts and "failing" not in counts:
        return None
    passed, failed, skipped = counts.get("passing", 0), counts.get("failing", 0), counts.get("pending", 0)
    return {"total": passed + failed + skipped, "failed": failed, "skipped": skipped, "passed": passed}


def parse_output(parser, text):
    return {"unittest": parse_unittest, "vitest": parse_vitest, "mocha": parse_mocha}[parser](text)


# ------------------------------------------------------------------------ helpers
def iso(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def jdump(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def inside(child, parent):
    try:
        return os.path.normcase(os.path.commonpath([os.path.realpath(child), os.path.realpath(parent)])) == os.path.normcase(os.path.realpath(parent))
    except ValueError:
        return False


def resolve_executable(name):
    if name in ("python", "python3"):
        return sys.executable  # the interpreter that runs agent-harness, not whatever 'python' an agent put on PATH
    return shutil.which(name)


def preflight_commands(commands, project_root):
    """Deterministic problems that make a validated verify command unrunnable, found WITHOUT running anything (so before any AI call).

    Returns a list of {"id", "code", "detail"}; empty means nothing was found, which is not a promise that the command passes. Codes:
    EXECUTABLE_NOT_FOUND, CWD_NOT_A_DIRECTORY, CWD_OUTSIDE_PROJECT, UNSAFE_ARGUMENTS (a .cmd/.bat shim would re-parse the arguments).
    A command restricted to another platform is skipped; a heavy command is checked like any other (its approval is a separate gate).
    """
    findings = []
    root = os.path.realpath(project_root)
    for cmd in commands:
        if cmd.get("platforms") and not any(sys.platform.startswith(p) for p in cmd["platforms"]):
            continue
        cid = cmd["id"]
        exe = resolve_executable(cmd["argv"][0])
        if not exe:
            findings.append({"id": cid, "code": "EXECUTABLE_NOT_FOUND", "detail": cmd["argv"][0]})
        elif process.is_batch_shim(exe) and not process.argv_is_batch_safe([exe] + cmd["argv"][1:]):
            findings.append({"id": cid, "code": "UNSAFE_ARGUMENTS", "detail": "characters that cmd.exe would re-interpret"})
        cwd = os.path.realpath(os.path.join(root, cmd["cwd"]))
        if os.path.commonpath([root, cwd]) != root:
            findings.append({"id": cid, "code": "CWD_OUTSIDE_PROJECT", "detail": cmd["cwd"]})
        elif not os.path.isdir(cwd):
            findings.append({"id": cid, "code": "CWD_NOT_A_DIRECTORY", "detail": cmd["cwd"]})
    return findings


def decide(cmd, outcome, parsed):
    """Pass/fail from the exit code and the output together. Returns (status, reasons)."""
    if outcome.spawn_error:
        return "FAIL", ["SPAWN_FAILED:" + outcome.spawn_error]
    if outcome.timed_out:
        return "FAIL", ["TIMEOUT"]
    if outcome.truncated:
        return "FAIL", ["OUTPUT_TRUNCATED"]
    if cmd["produces"] == "check" and cmd["parser"] == "exit-code":
        return ("PASS", []) if outcome.exit_code == 0 else ("FAIL", ["NONZERO_EXIT"])
    if parsed is None:
        return "FAIL", ["OUTPUT_NOT_PARSEABLE"] + ([] if outcome.exit_code == 0 else ["NONZERO_EXIT"])
    if parsed["total"] == 0:
        return "NOT_RUN", ["NO_TESTS_RAN"]  # nothing executed (some runners also exit non-zero then): not a pass, not a failure
    reasons = []
    if outcome.exit_code != 0:
        reasons.append("NONZERO_EXIT")
        if parsed["failed"] == 0:
            reasons.append("EXIT_CODE_CONTRADICTS_OUTPUT")  # failing exit but the output reports no failure
        return "FAIL", reasons
    if parsed["failed"] > 0:
        return "FAIL", ["EXIT_CODE_CONTRADICTS_OUTPUT", "TESTS_FAILED"]  # exit 0 although the output reports failures
    if parsed["passed"] < 1:
        return "NOT_RUN", ["NO_TESTS_RAN"]  # nothing was executed: not a pass, not a failure
    return "PASS", []


# ---------------------------------------------------------------------- main entry
def tree_snapshot(project_root, limit=60000):
    """Digest of the project's working tree: every file Git tracks plus untracked files that are not ignored, hashed by content.

    Returns {"treeSha256", "fileCount", "files": {path: sha256}} or None when the project is not a Git work tree, has too many files,
    or Git fails. A tracked file that is missing is recorded as "MISSING". The digest changes if any such file changes in any way.
    """
    import subprocess
    root = os.path.realpath(project_root)
    try:
        done = subprocess.run(["git", "-C", root, "ls-files", "-z", "-c", "-o", "--exclude-standard"], capture_output=True, timeout=120, shell=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if done.returncode != 0:
        return None
    names = sorted({n for n in done.stdout.decode("utf-8", "replace").split(chr(0)) if n})
    if len(names) > limit:
        return None
    files = {}
    for rel in names:
        full = os.path.join(root, *rel.split("/"))
        try:
            if os.path.islink(full) or not os.path.isfile(full):
                files[rel] = "MISSING" if not os.path.lexists(full) else "NOT_A_REGULAR_FILE"
                continue
            digest = hashlib.sha256()
            with open(full, "rb") as handle:
                for chunk in iter(lambda: handle.read(1 << 20), b""):
                    digest.update(chunk)
            files[rel] = digest.hexdigest()
        except OSError:
            files[rel] = "UNREADABLE"
    tree = hashlib.sha256(chr(10).join("%s%s%s" % (k, chr(0), files[k]) for k in sorted(files)).encode("utf-8")).hexdigest()
    return {"treeSha256": tree, "fileCount": len(files), "files": files}


def changed_between(before, after):
    """Paths whose hash differs between two tree_snapshot results (sorted)."""
    keys = set(before["files"]) | set(after["files"])
    return sorted(k for k in keys if before["files"].get(k) != after["files"].get(k))


def run_checks(commands, project_root, run_id, task_id, project_id, commit, out_dir, *, approved_heavy=(), denied_heavy=(), cancel_event=None,
               time_budget_s=None, platform=None, parent_env=None, snapshot=None, fail_fast=False):
    """Execute the profile's verification commands and write evidence plus a bundle under out_dir (which must not exist).

    commands: output of validate_commands (already trusted); approved_heavy: ids of heavy commands the caller has an approval for.
    Returns a summary dict. Raises RunnerError before running anything if a precondition is violated, Cancelled if cancelled.
    """
    platform = platform or sys.platform
    root = os.path.realpath(project_root)
    out = os.path.abspath(out_dir)
    if not os.path.isdir(root):
        raise RunnerError("PROJECT_ROOT_MISSING", "project root is not a directory")
    if inside(out, root) or inside(root, out):
        raise RunnerError("OUTPUT_NOT_SEPARATED", "the evidence directory must not be inside the project (or contain it)")
    for name, value in (("run id", run_id), ("task id", task_id), ("project id", project_id)):
        if not isinstance(value, str) or not ID_RE.match(value):
            raise RunnerError("BAD_IDENTITY", "invalid %s" % name)
    if not isinstance(commit, str) or not re.match(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$", commit):
        raise RunnerError("BAD_IDENTITY", "commit must be a full lowercase hex SHA")
    if not commands:
        raise RunnerError("NO_COMMANDS", "the profile declares no verification commands")
    prepared = []
    for cmd in commands:
        cwd = os.path.realpath(os.path.join(root, *cmd["cwd"].replace(chr(92), "/").split("/")))
        if not inside(cwd, root) or not os.path.isdir(cwd):
            raise RunnerError("CWD_OUTSIDE_PROJECT", "command '%s' working directory is not a directory inside the project" % cmd["id"])
        prepared.append((cmd, cwd))
    try:
        os.makedirs(out, exist_ok=False)  # never reuse an earlier evidence directory
        os.makedirs(os.path.join(out, "evidence"))
    except FileExistsError:
        raise RunnerError("OUTPUT_EXISTS", "the evidence directory already exists; earlier evidence is never reused")
    env, _ = process.build_child_env(parent_env)
    env["PYTHONDONTWRITEBYTECODE"] = "1"  # a stale .pyc (same size, same second) must never make old code pass
    started = time.time()
    deadline = None if time_budget_s is None else started + time_budget_s
    entries, claims, results = [], [], []

    def register(eid, kind, rel, data=None):
        full = os.path.join(out, "evidence", rel)
        if data is not None:
            with open(full, "wb") as handle:
                handle.write(data)
        with open(full, "rb") as handle:
            digest = sha(handle.read())
        entries.append({"id": eid, "kind": kind, "path": "evidence/" + rel, "sha256": digest})

    for cmd, cwd in prepared:
        cid = cmd["id"]
        record = {"id": cid, "argv": [redact.redact_text(a)[0] for a in cmd["argv"]], "cwd": cmd["cwd"], "heavy": cmd["heavy"], "timeoutSeconds": cmd["timeoutSeconds"]}
        status, reasons, exit_code, parsed = "NOT_RUN", [], None, None
        if fail_fast and any(r["status"] == "FAIL" for r in results):
            reasons = ["SKIPPED_AFTER_EARLIER_FAILURE"]  # the run cannot complete anyway; NOT_RUN keeps it honest that these did not run
        elif cmd.get("platforms") and not any(platform.startswith(p) for p in cmd["platforms"]):
            reasons = ["PLATFORM_UNAVAILABLE"]
        elif cmd["heavy"] and cid not in approved_heavy:
            reasons = ["APPROVAL_DENIED" if cid in denied_heavy else "APPROVAL_REQUIRED"]  # denied: the owner said no to an optional check; never a pass
        elif deadline is not None and time.time() >= deadline:
            reasons = ["TIME_BUDGET_EXHAUSTED"]
        else:
            exe = resolve_executable(cmd["argv"][0])
            if not exe:
                reasons = ["EXECUTABLE_NOT_FOUND"]
            else:
                argv = [exe] + cmd["argv"][1:]
                if process.is_batch_shim(exe) and not process.argv_is_batch_safe(argv):
                    raise RunnerError("UNSAFE_ARGUMENTS", "command '%s' has characters that cmd.exe would re-interpret" % cid)
                timeout = cmd["timeoutSeconds"] if deadline is None else max(1.0, min(cmd["timeoutSeconds"], deadline - time.time()))
                t0 = time.time()
                outcome = process.run_process(argv, cwd, env, b"", timeout, os.path.join(out, "evidence", cid + ".stdout.log"),
                                              os.path.join(out, "evidence", cid + ".stderr.log"), MAX_OUTPUT_BYTES, cancel_event)
                t1 = time.time()
                if outcome.spawn_error:  # the program never started, so no log was written: keep the evidence complete instead of failing on a missing file
                    for log, text in ((outcome.stdout_path, ""), (outcome.stderr_path, "spawn failed: %s\n" % outcome.spawn_error)):
                        if not os.path.exists(log):
                            with open(log, "w", encoding="utf-8", newline="\n") as handle:
                                handle.write(text)
                if outcome.cancelled:
                    raise Cancelled()
                exit_code = outcome.exit_code
                if cmd["parser"] != "exit-code":
                    parsed = parse_output(cmd["parser"], (outcome.stdout + b"\n" + outcome.stderr).decode("utf-8", "replace"))
                status, reasons = decide(cmd, outcome, parsed)
                record.update(startedAt=iso(t0), finishedAt=iso(t1), durationMs=int((t1 - t0) * 1000), exitCode=exit_code, timedOut=outcome.timed_out,
                              outputTruncated=outcome.truncated, secretsRedacted=outcome.redactions, parsed=parsed)
                for stream in ("stdout", "stderr"):
                    register("%s-%s" % (cid, stream), "log", "%s.%s.log" % (cid, stream))
        record.update(status=status, reasons=reasons)
        register(cid + "-run", "log", cid + ".run.json", jdump(record))
        evidence_id = cid + "-run"
        if parsed is not None and cmd["produces"] == "test-results":
            doc = {"schemaVersion": "ah.test-results.v1", "runId": run_id, "commitSha": commit, "passed": parsed["passed"], "failed": parsed["failed"], "skipped": parsed["skipped"]}
            register(cid + "-tests", "test-results", cid + ".test-results.json", jdump(doc))
            claims.append({"type": "tests", "evidenceId": cid + "-tests", "passed": parsed["passed"], "failed": parsed["failed"], "skipped": parsed["skipped"]})
            evidence_id = cid + "-tests"
        claim = {"type": "check", "name": cid, "status": status}
        if status != "NOT_RUN" or exit_code is not None:
            claim["evidenceId"] = evidence_id
        claims.append(claim)
        results.append({"id": cid, "status": status, "reasons": reasons, "exitCode": exit_code, "parsed": parsed})
    if snapshot is not None:  # ties the evidence to the exact tree the commands ran against, not only to the start commit
        register("snapshot", "other", "snapshot.json", jdump(dict(snapshot, schemaVersion="ah.snapshot.v1", runId=run_id, baseCommit=commit)))
    finished = time.time()
    all_pass = all(r["status"] == "PASS" for r in results)
    first_bad = next((r["exitCode"] for r in results if r["status"] != "PASS" and r["exitCode"]), None)
    bundle = {
        "schemaVersion": "ah.evidence.v1", "runId": run_id, "taskId": task_id, "projectId": project_id, "commitSha": commit,
        "run": {"status": "COMPLETED", "exitCode": 0 if all_pass else (first_bad or 1), "startedAt": iso(started), "finishedAt": iso(finished)},
        "evidence": entries, "claims": [{"type": "outcome", "status": "PASS" if all_pass else "FAIL"}] + claims,
    }
    data = jdump(bundle)
    with open(os.path.join(out, "bundle.json"), "wb") as handle:
        handle.write(data)
    return {"bundle": os.path.join(out, "bundle.json"), "bundleSha256": sha(data), "evidenceDir": os.path.join(out, "evidence"), "allPass": all_pass,
            "commands": results, "startedAt": iso(started), "finishedAt": iso(finished), "durationMs": int((finished - started) * 1000)}
