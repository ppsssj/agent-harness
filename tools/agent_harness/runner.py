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
PARSERS = ("exit-code", "unittest", "vitest")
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
def validate_commands(commands):
    """Strict validation of profile.commands. Returns the list of command dicts (empty if none are declared)."""
    if commands is None:
        return []
    if not isinstance(commands, dict) or set(commands) - {"notes", "allowedExecutables", "verify"}:
        raise InputError("commands may only contain notes, allowedExecutables, verify")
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
        if (not isinstance(argv, list) or not argv or not all(isinstance(a, str) and a and not re.search(r"[\x00\r\n]", a) for a in argv)):
            raise InputError("%s.argv must be a non-empty list of non-empty strings without NUL or newlines" % where)
        if argv[0] not in allowed:
            raise InputError("%s.argv[0] '%s' is not in commands.allowedExecutables" % (where, argv[0]))
        cwd = cmd.get("cwd", ".")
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


def parse_output(parser, text):
    return {"unittest": parse_unittest, "vitest": parse_vitest}[parser](text)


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
def run_checks(commands, project_root, run_id, task_id, project_id, commit, out_dir, *, approved_heavy=(), cancel_event=None,
               time_budget_s=None, platform=None, parent_env=None):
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
        if cmd.get("platforms") and not any(platform.startswith(p) for p in cmd["platforms"]):
            reasons = ["PLATFORM_UNAVAILABLE"]
        elif cmd["heavy"] and cid not in approved_heavy:
            reasons = ["APPROVAL_REQUIRED"]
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
