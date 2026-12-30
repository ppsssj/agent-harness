"""Role contracts (agents/roles.json), role -> ExecutionPolicy mapping, prompt builders, completion gate."""
import json
import os

from .hosts import contract as c
from .jsonutil import InputError

ROLES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "agents", "roles.json")
REQUIRED_ROLE_KEYS = ("purpose", "usesHost", "readScope", "writeScope", "tools", "input", "output", "exitConditions",
                      "verificationResponsibility", "enforcement")
REVIEW_VERDICTS = ("NO_BLOCKING_FINDINGS", "BLOCKING_FINDINGS", "UNABLE_TO_REVIEW")


def load_roles(path=None):
    path = path or ROLES_PATH
    try:
        with open(path, "rb") as handle:
            data = json.loads(handle.read().decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise InputError("cannot load roles file: %s" % exc.__class__.__name__)
    if data.get("schemaVersion") != "ah.roles.v1" or not isinstance(data.get("roles"), dict):
        raise InputError("roles file has the wrong schemaVersion or no roles")
    for name, role in data["roles"].items():
        missing = [k for k in REQUIRED_ROLE_KEYS if k not in role]
        if missing or not c.ROLE_RE.match(name):
            raise InputError("role '%s' is invalid (missing %s)" % (name, missing))
        if any(t not in c.TOOLS for t in role["tools"]):
            raise InputError("role '%s' lists an unknown tool" % name)
        if name != "implementer" and role["writeScope"] and role["usesHost"] and not role["tools"]:
            raise InputError("role '%s' has a write scope but no tools" % name)
        if not role["usesHost"] and role["tools"]:
            raise InputError("role '%s' does not use a host but lists tools" % name)
    return data["roles"]


def policy_for(role_name, roles=None, write_scope=(), extra_tools=(), approval_id=None, max_input_tokens=None, stream_stop_mode="completed"):
    """Build the ExecutionPolicy for a role. The implementer must be given an explicit write scope."""
    roles = roles or load_roles()
    if role_name not in roles:
        raise InputError("unknown role '%s'" % role_name)
    role = roles[role_name]
    if not role["usesHost"]:
        raise InputError("role '%s' does not run on a host" % role_name)
    tools = tuple(role["tools"]) + tuple(t for t in extra_tools if t not in role["tools"])
    if extra_tools and role_name != "implementer":
        raise InputError("only the implementer may be granted extra tools")
    if role_name == "implementer" and not write_scope:
        raise InputError("implementer requires an explicit write_scope")
    if role_name != "implementer" and write_scope:
        raise InputError("only the implementer may have a write scope")
    return c.ExecutionPolicy(allow_tools=tools, write_scope=tuple(write_scope), host_limited_ok=bool(role.get("hostLimitedOk")),
                             approval_id=approval_id, max_input_tokens_per_call=max_input_tokens, stream_stop_mode=stream_stop_mode)


def build_reviewer_prompt(task_spec, artifact_paths, verifier_summary, diff_text=None, redactions=0, **forbidden):
    """The reviewer never sees the implementer's narrative; passing it is an error, not a warning."""
    if forbidden:
        raise InputError("reviewer input must not include: %s" % ", ".join(sorted(forbidden)))
    if not isinstance(task_spec, str) or not task_spec.strip():
        raise InputError("task_spec is required")
    paths = "\n".join("- " + p for p in artifact_paths) or "- (none supplied)"
    if diff_text:  # computed by the controller from Git, so the review does not depend on the host being able to read files
        paths += "\n\nCHANGE UNDER REVIEW (unified diff computed by the controller, not written by the implementer):\n" + diff_text
    if redactions:  # the reviewer must know that what it reads is not the exact source
        paths += ("\n\nREDACTION NOTICE: the controller replaced %d secret-like value(s) in the material above with the literal [REDACTED]. "
                  "The real files contain different text there. Do not report [REDACTED] as a defect, do not guess what it hides, and if a judgement "
                  "depends on a redacted value say so instead of judging it." % redactions)
    return ("You are an independent reviewer. Do not modify any file. Judge the change only from the task specification, "
            "the listed artifacts, and the verifier result. Do not assume the change works. "
            "Do not run commands to read files: the change is included below when available.\n\n"
            "TASK SPECIFICATION:\n%s\n\nARTIFACTS TO READ:\n%s\n\nVERIFIER RESULT (authoritative, produced by code):\n%s\n\n"
            "Reply with findings, then a final line of exactly the form 'VERDICT: <one of %s>'." % (task_spec.strip(), paths, verifier_summary, ", ".join(REVIEW_VERDICTS)))


def decide_completion(verification_result, expected_run_id, review_verdict=None, require_review=True, host_results=()):
    """Deterministic completion gate. Only a VERIFIED verifier result (exit 0, matching run) can complete a task.

    A reviewer's approval, an implementer's success claim, or a SUCCEEDED host status can never override it.
    """
    reasons = []
    vr = verification_result if isinstance(verification_result, dict) else {}
    if not vr:
        reasons.append("VERIFIER_RESULT_MISSING")
    else:
        if vr.get("schemaVersion") != "ah.verification-result.v1":
            reasons.append("VERIFIER_RESULT_WRONG_SCHEMA")
        if vr.get("runId") != expected_run_id:
            reasons.append("VERIFIER_RESULT_RUN_MISMATCH")
        if vr.get("status") != "VERIFIED" or vr.get("exitCode") != 0:
            reasons.append("VERIFIER_" + str(vr.get("status", "UNKNOWN")))
    for host_result in host_results:
        if host_result.get("executionStatus") != c.SUCCEEDED:
            reasons.append("HOST_%s:%s" % (host_result.get("role"), host_result.get("executionStatus")))
        if host_result.get("policyViolations"):
            reasons.append("HOST_POLICY_VIOLATION:%s" % host_result.get("role"))
    if review_verdict is None:
        if require_review:
            reasons.append("REVIEW_MISSING")
    elif review_verdict not in REVIEW_VERDICTS:
        reasons.append("REVIEW_VERDICT_INVALID")
    elif review_verdict != "NO_BLOCKING_FINDINGS":
        reasons.append("REVIEW_" + review_verdict)
    return {"state": "COMPLETE" if not reasons else "NOT_COMPLETE", "reasons": sorted(set(reasons))}
