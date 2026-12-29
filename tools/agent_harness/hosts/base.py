"""Common adapter pipeline: validate, gate, spawn, classify, snapshot, record. Standard library only."""
import fnmatch
import hashlib
import json
import os
import threading

from .. import telemetry
from ..jsonutil import InputError
from . import contract as c
from . import process, redact, stream_usage

SNAPSHOT_FILE_LIMIT = 50_000
HASH_FILE_LIMIT = 2 * 1024 * 1024        # files up to this size are compared by content hash, not only size and mtime
HASH_TOTAL_LIMIT = 256 * 1024 * 1024
FORBIDDEN_FLAGS = (
    "--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "bypassPermissions",
    "--dangerously-bypass-approvals-and-sandbox", "--dangerously-bypass-hook-trust", "danger-full-access",
    "--approve-for-me", "--trust", "--bare", "--cloud", "--remote", "--oss", "--worktree",
    "--api-key", "--resume", "--continue", "--session-id", "--from-pr",
)


def snapshot_tree(root, limit=SNAPSHOT_FILE_LIMIT):
    """Map relative path -> (size, mtime_ns, sha256 or None) for every file below root, skipping .git.

    Content is hashed for small files so a same-size rewrite inside one timestamp tick is still caught.
    Returns None when the tree has more than `limit` files.
    """
    snap, count, hashed = {}, 0, 0
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d != ".git"]
        for name in files:
            count += 1
            if count > limit:
                return None
            full = os.path.join(base, name)
            try:
                st = os.lstat(full)
            except OSError:
                continue
            digest = None
            if st.st_size <= HASH_FILE_LIMIT and hashed + st.st_size <= HASH_TOTAL_LIMIT:
                try:
                    with open(full, "rb") as handle:
                        digest = hashlib.sha256(handle.read()).hexdigest()
                    hashed += st.st_size
                except OSError:
                    digest = None
            snap[os.path.relpath(full, root).replace(os.sep, "/")] = (st.st_size, st.st_mtime_ns, digest)
    return snap


def changed_paths(before, after):
    keys = set(before) | set(after)
    return sorted(k for k in keys if before.get(k) != after.get(k))


def path_allowed(path, patterns):
    return any(fnmatch.fnmatchcase(path, p.replace(chr(92), "/")) for p in patterns)


class HostAdapter:
    """Subclasses define the CLI specifics; this class defines what every run must do."""

    name = "base"
    real = False            # real adapters need an approval id and a verified subscription login
    telemetry_format = None
    capabilities = {}

    def __init__(self, command_prefix=None, env=None):
        self._command_prefix = list(command_prefix) if command_prefix else None
        self._parent_env = env

    # ---- hooks -------------------------------------------------------------
    def command_prefix(self):
        raise NotImplementedError

    def build_argv(self, request, workdir):
        """Return (argv_tail, unsupported_reasons). The prompt is never part of argv (sent on stdin)."""
        raise NotImplementedError

    def preflight(self, env, request):
        """Return {'ok': bool, 'authMethod': str|None, 'reasons': [..], 'version': str|None}. No model call."""
        return {"ok": True, "authMethod": None, "reasons": [], "version": None}

    def classify(self, outcome, request):
        """Return dict(status, reasons, structured, session_id, model)."""
        raise NotImplementedError

    def monitor_for(self, request):
        """Optional callable(stdout bytes) -> stop reason, polled while the child runs. Adapters override it; the default watches nothing."""
        return None

    def execute(self, argv, request, env, stdout_path, stderr_path, cancel_event):
        return process.run_process(argv, request.project_root, env, request.prompt.encode("utf-8"), request.timeout_s,
                                   stdout_path, stderr_path, request.policy.max_output_bytes, cancel_event, monitor=self.monitor_for(request))

    # ---- pipeline ----------------------------------------------------------
    def run(self, request, cancel_event=None):
        c.validate_request(request)
        result = c.new_result(request, self.name)
        policy = request.policy

        def finish(status, *reasons, **extra):
            result["executionStatus"] = status
            result["failureReasons"] = sorted(set(result["failureReasons"]) | set(reasons))
            result.update(extra)
            return result

        if policy.allow_api_key:
            return finish(c.BLOCKED, "API_KEY_EXECUTION_FORBIDDEN")
        if self.real and not policy.approval_id:
            return finish(c.BLOCKED, "APPROVAL_REQUIRED")
        env, forbidden_present = process.build_child_env(self._parent_env)
        if forbidden_present:
            result["warnings"].append("FORBIDDEN_ENV_NOT_PASSED_TO_CHILD:" + ",".join(forbidden_present))
        prefix = self.command_prefix()
        if not prefix:
            return finish(c.BLOCKED, "EXECUTABLE_NOT_FOUND")
        tail, unsupported = self.build_argv(request, request.project_root)
        if unsupported:
            result["unsupported"] = sorted(unsupported)
            return finish(c.UNSUPPORTED, *unsupported)
        argv = prefix + tail
        forbidden = [a for a in tail if a in FORBIDDEN_FLAGS]
        if forbidden:
            return finish(c.BLOCKED, "FORBIDDEN_FLAG_IN_ARGV")
        if process.is_batch_shim(prefix[0]) and not process.argv_is_batch_safe(argv + [request.project_root]):
            return finish(c.BLOCKED, "UNSAFE_CHARACTERS_FOR_BATCH_SHIM")
        result["argv"] = [redact.redact_text(a)[0] for a in tail]
        if self.real:
            pre = self.preflight(env, request)
            result["authMethod"] = c.measured(pre["authMethod"]) if pre.get("authMethod") else c.unknown("NOT_REPORTED")
            if pre.get("version"):
                result["warnings"].append("HOST_VERSION:" + pre["version"])
            if not pre["ok"]:
                return finish(c.BLOCKED, *pre["reasons"])

        before = None
        if policy.check_writes:
            before = snapshot_tree(request.project_root)
            if before is None:
                return finish(c.BLOCKED, "TREE_TOO_LARGE_TO_SNAPSHOT")

        run_dir = None
        if request.log_root:
            run_dir = os.path.join(request.log_root, request.run_id, "%s-%s" % (request.task_id, request.role))
            try:
                os.makedirs(run_dir, exist_ok=False)  # atomic: a second execution of the same task/role/run is refused
            except FileExistsError:
                return finish(c.BLOCKED, "DUPLICATE_EXECUTION")
            except OSError:
                return finish(c.ERROR, "LOG_DIR_NOT_WRITABLE")
        stdout_path = os.path.join(run_dir, "stdout.log") if run_dir else os.devnull
        stderr_path = os.path.join(run_dir, "stderr.log") if run_dir else os.devnull
        outcome = self.execute(argv, request, env, stdout_path, stderr_path, cancel_event or threading.Event())

        result["stdoutPath"] = stdout_path if run_dir else None
        result["stderrPath"] = stderr_path if run_dir else None
        result["exitCode"] = outcome.exit_code
        result["timedOut"], result["cancelled"] = outcome.timed_out, outcome.cancelled
        result["outputTruncated"] = outcome.truncated
        result["secretsRedacted"] = outcome.redactions
        result["warnings"].extend(outcome.notes)
        if outcome.duration_ms is not None:
            result["durationMs"] = c.measured(outcome.duration_ms)

        if before is not None:
            after = snapshot_tree(request.project_root)
            if after is None:
                result["policyViolations"].append("SNAPSHOT_AFTER_FAILED")
            else:
                changed = changed_paths(before, after)
                result["changedPaths"] = changed[:50]
                bad = [p for p in changed if not path_allowed(p, policy.write_scope)]
                if bad:
                    result["policyViolations"].append("WRITE_OUTSIDE_SCOPE" if policy.write_scope else "READ_ONLY_VIOLATION")
                    result["warnings"].append("VIOLATING_PATHS:" + ",".join(bad[:10]))

        if (outcome.timed_out or outcome.cancelled or outcome.monitor_stop) and run_dir and os.path.isfile(stdout_path):
            try:
                with open(stdout_path, "rb") as handle:
                    observed, responses = stream_usage.input_side_tokens(handle.read())
                if responses:  # the final usage of an interrupted call stays UNKNOWN; what the stream showed is kept as a separate lower bound
                    result["partialUsage"] = {"observedInputSideTokens": observed, "responsesObserved": responses, "basis": "STREAM_LOWER_BOUND_OUTPUT_UNKNOWN"}
            except OSError:
                pass
        if outcome.spawn_error:
            finish(c.ERROR, "SPAWN_FAILED:" + outcome.spawn_error)
        elif outcome.timed_out:
            finish(c.TIMED_OUT, "TIMEOUT")
        elif outcome.cancelled:
            finish(c.CANCELLED, "CANCELLED")
        elif outcome.monitor_stop:  # a budget monitor stopped the call: no final usage exists, so it stays UNKNOWN rather than a guess
            finish(c.FAILED, outcome.monitor_stop.split(":")[0])
            result["warnings"].append("MONITOR_STOP:" + outcome.monitor_stop)
        else:
            verdict = self.classify(outcome, request)
            result["structuredResult"] = verdict.get("structured")
            if verdict.get("session_id"):
                result["sessionId"] = c.measured(verdict["session_id"])
            else:
                result["sessionId"] = c.unknown("NOT_REPORTED_BY_SOURCE")
            if verdict.get("model"):
                result["model"] = c.measured(verdict["model"])
            else:
                result["model"] = c.unknown("NOT_REPORTED_BY_SOURCE")
            finish(verdict["status"], *verdict.get("reasons", []))
            if outcome.truncated and result["executionStatus"] == c.SUCCEEDED:
                finish(c.INVALID_OUTPUT, "OUTPUT_TRUNCATED")

        self._attach_telemetry(result, outcome, request)
        if result["policyViolations"] and result["executionStatus"] == c.SUCCEEDED:
            finish(c.FAILED, *result["policyViolations"])  # a run that broke its scope never reports success
        if run_dir:
            path = os.path.join(run_dir, "host-result.json")
            result["resultPath"] = path
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
        return result

    def _attach_telemetry(self, result, outcome, request):
        if not self.telemetry_format or not outcome.stdout or result["executionStatus"] in (c.BLOCKED, c.UNSUPPORTED, c.ERROR):
            result["telemetryStatus"] = "NOT_AVAILABLE"
            return
        mode = "subscription-cli" if self.real and result["authMethod"]["status"] == "MEASURED" else "unknown"
        try:
            record = telemetry.normalize(outcome.stdout, self.telemetry_format, run_id=request.run_id, agent_role=request.role, execution_mode=mode)
        except InputError as exc:
            result["telemetryStatus"] = "UNPARSEABLE"
            result["warnings"].append("TELEMETRY_INPUT_ERROR:" + redact.redact_text(str(exc))[0][:200])
            return
        result["telemetry"] = record
        result["telemetryStatus"] = record["completeness"]
