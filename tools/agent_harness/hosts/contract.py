"""Host adapter contract: request, execution policy, result. Standard library only."""
import os
import re
from dataclasses import dataclass, field
from typing import Optional, Tuple

from ..jsonutil import InputError

REQUEST_VERSION = "ah.host-request.v1"
RESULT_VERSION = "ah.host-result.v1"

# executionStatus values. Only SUCCEEDED means "the host ran and returned a complete, successful answer".
SUCCEEDED = "SUCCEEDED"
FAILED = "FAILED"
TIMED_OUT = "TIMED_OUT"
CANCELLED = "CANCELLED"
BLOCKED = "BLOCKED"            # refused before spawning (policy, approval, auth, isolation)
UNSUPPORTED = "UNSUPPORTED"    # the host cannot honour a requested option exactly
INVALID_OUTPUT = "INVALID_OUTPUT"  # exit 0 but output unparseable, partial, or without a terminal result
ERROR = "ERROR"                # adapter-side failure (spawn error etc.)
STATUSES = (SUCCEEDED, FAILED, TIMED_OUT, CANCELLED, BLOCKED, UNSUPPORTED, INVALID_OUTPUT, ERROR)

# Host-neutral tool vocabulary used by roles and policies.
TOOLS = ("read", "search", "edit", "write", "shell", "web")
READ_ONLY_TOOLS = ("read", "search")
MAX_TIMEOUT_SECONDS = 600
DEFAULT_MAX_OUTPUT_BYTES = 8 * 1024 * 1024

ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}$")
ROLE_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


@dataclass(frozen=True)
class ExecutionPolicy:
    """What the host may do. Defaults grant nothing.

    allow_tools: host-neutral tool names the host should expose.
    write_scope: relative glob patterns the run may change; an empty tuple means read-only.
        Enforced by the adapter as a *post-run detection* (changes are reported, not reverted).
    host_limited_ok: accept a host that cannot enforce allow_tools exactly (Codex exec has only a
        coarse sandbox); the limitation is recorded in the result instead of silently ignored.
    allow_api_key: must stay False; API-key execution is not implemented and is refused.
    approval_id: required by real adapters; identifies the human approval being relied on.
    """

    allow_tools: Tuple[str, ...] = ()
    write_scope: Tuple[str, ...] = ()
    host_limited_ok: bool = False
    allow_api_key: bool = False
    require_subscription_auth: bool = True
    accept_user_extensions: bool = False
    check_writes: bool = True
    approval_id: Optional[str] = None
    max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES
    max_input_tokens_per_call: Optional[int] = None  # stream-monitored cap on input-side tokens; only the Claude adapter in stream mode honours it
    stream_stop_mode: str = "completed"              # "predicted" stops before the response that would cross the cap (AH-18)


@dataclass(frozen=True)
class HostRequest:
    task_id: str
    run_id: str
    project_root: str
    role: str
    prompt: str
    timeout_s: float
    policy: ExecutionPolicy = field(default_factory=ExecutionPolicy)
    model_preference: Optional[str] = None
    log_root: Optional[str] = None


def validate_request(request):
    """Raise InputError for a malformed request (a caller bug, not a host outcome)."""
    errors = []
    for name in ("task_id", "run_id"):
        if not isinstance(getattr(request, name), str) or not ID_RE.match(getattr(request, name)):
            errors.append("%s must match %s" % (name, ID_RE.pattern))
    if not isinstance(request.role, str) or not ROLE_RE.match(request.role):
        errors.append("role must match %s" % ROLE_RE.pattern)
    if not isinstance(request.prompt, str) or not request.prompt.strip() or len(request.prompt) > 200_000 or "\x00" in request.prompt:
        errors.append("prompt must be a non-empty string under 200000 characters without NUL")
    if isinstance(request.timeout_s, bool) or not isinstance(request.timeout_s, (int, float)) or not 0 < request.timeout_s <= MAX_TIMEOUT_SECONDS:
        errors.append("timeout_s must be in (0, %d]" % MAX_TIMEOUT_SECONDS)
    if request.model_preference is not None and (not isinstance(request.model_preference, str) or not MODEL_RE.match(request.model_preference)):
        errors.append("model_preference must match %s" % MODEL_RE.pattern)
    if not isinstance(request.project_root, str) or not os.path.isdir(request.project_root):
        errors.append("project_root must be an existing directory")
    policy = request.policy
    if not isinstance(policy, ExecutionPolicy):
        errors.append("policy must be an ExecutionPolicy")
    else:
        if any(t not in TOOLS for t in policy.allow_tools):
            errors.append("allow_tools must be a subset of %s" % ", ".join(TOOLS))
        for pattern in policy.write_scope:
            if not isinstance(pattern, str) or not pattern or pattern.startswith(("/", "..")) or ":" in pattern or ".." in pattern.replace(chr(92), "/").split("/"):
                errors.append("write_scope pattern %r must be a relative glob without '..'" % (pattern,))
        if policy.write_scope and not ({"edit", "write", "shell"} & set(policy.allow_tools)):
            errors.append("write_scope given but allow_tools has no write-capable tool")
        if {"edit", "write"} & set(policy.allow_tools) and not policy.write_scope:
            errors.append("edit/write tools require a non-empty write_scope")
        if not isinstance(policy.max_output_bytes, int) or not 1024 <= policy.max_output_bytes <= 256 * 1024 * 1024:
            errors.append("max_output_bytes must be between 1 KiB and 256 MiB")
        cap = policy.max_input_tokens_per_call
        if cap is not None and (type(cap) is not int or cap < 1000):
            errors.append("max_input_tokens_per_call must be an integer >= 1000")
        if policy.stream_stop_mode not in ("completed", "predicted"):
            errors.append("stream_stop_mode must be completed or predicted")
        if policy.approval_id is not None and (not isinstance(policy.approval_id, str) or not ID_RE.match(policy.approval_id)):
            errors.append("approval_id must match %s" % ID_RE.pattern)
    if errors:
        raise InputError("; ".join(errors))


def unknown(reason):
    return {"status": "UNKNOWN", "value": None, "reason": reason}


def measured(value):
    return {"status": "MEASURED", "value": value}


def new_result(request, host):
    """A fully populated result skeleton; every field is explicit, nothing defaults to success."""
    return {
        "schemaVersion": RESULT_VERSION,
        "taskId": request.task_id, "runId": request.run_id, "role": request.role, "host": host,
        "executionStatus": ERROR, "exitCode": None, "timedOut": False, "cancelled": False,
        "durationMs": unknown("NOT_RUN"),
        "stdoutPath": None, "stderrPath": None, "resultPath": None,
        "outputTruncated": False, "secretsRedacted": 0,
        "sessionId": unknown("NOT_RUN"),
        "model": unknown("NOT_RUN"),
        "structuredResult": None,
        "telemetry": None, "telemetryStatus": "NOT_RUN",
        "failureReasons": [], "unsupported": [], "warnings": [],
        "policyViolations": [], "changedPaths": [],
        "argv": None, "authMethod": unknown("NOT_CHECKED"),
        "approvalId": request.policy.approval_id,
        "retries": 0,
    }
