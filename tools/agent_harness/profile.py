"""Project profile contract (ah.profile.v1): the project-owned definition of what counts as verified.

A profile is data. agent-harness core never contains project-specific logic; it validates the profile, derives the
verification policy and its digest from it, and checks a workflow spec against it. The implementing agent must
not be able to edit the profile, the policy, the baselines, or the evidence; `check_workflow_spec` refuses specs
that would let it.
"""
import fnmatch
import hashlib
import re

from . import evidence, runner
from decimal import Decimal

from .jsonutil import InputError, dec_str, is_number, to_decimal
from .workflow.ledger import canonical

PROFILE_VERSION = "ah.profile.v1"
ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
ROLE_NAMES = ("planner", "implementer", "reviewer", "verifier", "reporter")
KNOWN_APPROVAL_ACTIONS = ("heavy_host_test", "host_state_change", "privilege_escalation", "system_config_change", "network_change", "delete_evidence",
                          "merge_main", "deploy_release", "paid_api_call", "credential_change", "git_history_rewrite", "real_ai_workflow",
                          "input_device_control")  # driving the real mouse or keyboard of the user's PC (screen-coordinate automation)
TOP_KEYS = ("schemaVersion", "profileId", "version", "status", "description", "commands", "evidence", "performance", "resourceLimits",
            "approvals", "roles", "protected", "importer")


def _obj(value, where, required=(), optional=()):
    if not isinstance(value, dict):
        raise InputError("%s must be an object" % where)
    missing = [k for k in required if k not in value]
    extra = [k for k in value if k not in required and k not in optional]
    if missing or extra:
        raise InputError("%s: missing %s, unknown %s" % (where, missing, extra))
    return value


def _globs(value, where):
    if not isinstance(value, list) or not all(isinstance(g, str) and g and not g.startswith(("/", chr(92))) and ":" not in g
                                                and ".." not in g.replace(chr(92), "/").split("/") for g in value):
        raise InputError("%s must be a list of relative globs without '..'" % where)
    return value


def validate_profile(profile):
    """Strictly validate a profile object. Returns it unchanged; raises InputError otherwise."""
    top = _obj(profile, "profile", ("schemaVersion", "profileId", "version", "status", "evidence", "roles", "protected", "approvals"),
               tuple(k for k in TOP_KEYS if k not in ("schemaVersion", "profileId", "version", "status", "evidence", "roles", "protected", "approvals")))
    if top["schemaVersion"] != PROFILE_VERSION:
        raise InputError("schemaVersion must be '%s'" % PROFILE_VERSION)
    if not isinstance(top["profileId"], str) or not ID_RE.match(top["profileId"]):
        raise InputError("profileId must match %s" % ID_RE.pattern)
    if top["status"] not in ("DRAFT", "APPROVED"):
        raise InputError("status must be DRAFT or APPROVED (APPROVED is set by the project owner, never by an agent)")
    ev = _obj(top["evidence"], "evidence", ("policy",), ("requiredKinds", "requiredChecks", "roots"))
    policy = ev["policy"]
    if not isinstance(policy, dict) or policy.get("schemaVersion") != evidence.POLICY_VERSION:
        raise InputError("evidence.policy must be an ah.policy.v1 object")
    effective = evidence.load_policy(policy)  # raises InputError on a bad policy
    for kind in ev.get("requiredKinds", []):
        if kind not in evidence.KINDS:
            raise InputError("evidence.requiredKinds contains an unknown kind '%s'" % kind)
    if ev.get("requiredKinds") and sorted(ev["requiredKinds"]) != sorted(effective["requiredEvidenceKinds"]):
        raise InputError("evidence.requiredKinds must equal policy.requiredEvidenceKinds (one source of truth)")
    if ev.get("requiredChecks") is not None and sorted(ev["requiredChecks"]) != sorted(effective["requiredChecks"]):
        raise InputError("evidence.requiredChecks must equal policy.requiredChecks (one source of truth)")
    approvals = _obj(top["approvals"], "approvals", ("required",))
    for i, item in enumerate(approvals["required"]):
        entry = _obj(item, "approvals.required[%d]" % i, ("action", "reason"))
        if entry["action"] not in KNOWN_APPROVAL_ACTIONS:
            raise InputError("approvals.required[%d].action must be one of %s" % (i, ", ".join(KNOWN_APPROVAL_ACTIONS)))
    roles = _obj(top["roles"], "roles", ROLE_NAMES)
    for name in ROLE_NAMES:
        role = _obj(roles[name], "roles.%s" % name, ("read", "write", "tools"))
        _globs(role["read"], "roles.%s.read" % name)
        _globs(role["write"], "roles.%s.write" % name)
        if name != "implementer" and role["write"]:
            raise InputError("only the implementer may have write globs (roles.%s.write)" % name)
        if name == "implementer" and not role["write"]:
            raise InputError("the implementer needs explicit write globs")
    protected = _obj(top["protected"], "protected", ("globs",), ("notes",))
    _globs(protected["globs"], "protected.globs")
    if not protected["globs"]:
        raise InputError("protected.globs must list the verification inputs the agent may never write (profile, policy, baselines, evidence)")
    for pattern in roles["implementer"]["write"]:
        for guarded in protected["globs"]:
            if patterns_may_overlap(pattern, guarded):
                raise InputError("implementer write glob '%s' may overlap protected glob '%s'" % (pattern, guarded))
    commands = runner.validate_commands(top.get("commands"))
    if commands:
        ids = {c["id"] for c in commands}
        missing = [name for name in effective["requiredChecks"] if name not in ids]
        if missing:
            raise InputError("required checks have no command in commands.verify: %s" % missing)
    limits = top.get("resourceLimits")
    if limits is not None:
        _obj(limits, "resourceLimits", (), tuple(limits))
        for key, value in limits.items():
            if isinstance(value, bool) or not is_number(value) or to_decimal(value) <= 0:
                raise InputError("resourceLimits.%s must be a positive number" % key)
    return top


def _segment_match(a, b):
    return a == "**" or b == "**" or fnmatch.fnmatchcase(a, b) or fnmatch.fnmatchcase(b, a) or a == b


def patterns_may_overlap(a, b):
    """Conservative test: could one path match both globs? True when unsure (never a false 'disjoint')."""
    sa, sb = a.replace(chr(92), "/").split("/"), b.replace(chr(92), "/").split("/")
    for x, y in zip(sa, sb):
        if x == "**" or y == "**":
            return True
        if not _segment_match(x, y):
            return False
    return True


def _plain(obj):
    """Decimals (parsed JSON numbers) become canonical strings so the digest does not depend on float formatting."""
    if isinstance(obj, dict):
        return {k: _plain(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v) for v in obj]
    if isinstance(obj, Decimal):
        return "decimal:" + dec_str(obj)
    return obj


def _plain_policy(policy):
    """The policy as plain JSON (numbers that were parsed as Decimal become ordinary numbers/strings)."""
    return {k: (format(v, "f") if isinstance(v, Decimal) and k.endswith("Tolerance") else (int(v) if isinstance(v, Decimal) else v)) for k, v in policy.items()}


def profile_digest(profile):
    return hashlib.sha256(canonical(_plain(profile))).hexdigest()


def effective_policy(profile):
    policy = evidence.load_policy(profile["evidence"]["policy"])
    return policy, evidence.policy_digest(policy)


def check_workflow_spec(profile, spec_obj, expected_profile_digest=None):
    """Return a list of violation codes. Empty means the spec does not let the agent weaken what 'verified' means."""
    problems = []
    if expected_profile_digest is not None and profile_digest(profile) != expected_profile_digest:
        problems.append("PROFILE_DIGEST_MISMATCH")
    if profile.get("status") != "APPROVED":
        problems.append("PROFILE_NOT_APPROVED")
    _, digest = effective_policy(profile)
    verify = (spec_obj.get("verify") or {}) if isinstance(spec_obj, dict) else {}
    checks = spec_obj.get("checks") if isinstance(spec_obj, dict) else None
    if checks is not None:  # the controller takes commands and policy from the profile itself, pinned by this digest
        if not isinstance(checks, dict) or checks.get("profileDigest") != profile_digest(profile):
            problems.append("SPEC_DOES_NOT_PIN_THE_PROFILE_DIGEST")
    elif verify.get("requiredPolicyDigest") != digest:
        problems.append("SPEC_DOES_NOT_PIN_THE_PROFILE_POLICY_DIGEST")
    implement = (((spec_obj.get("steps") or {}).get("implement")) or {}) if isinstance(spec_obj, dict) else {}
    allowed = profile["roles"]["implementer"]["write"]
    for pattern in implement.get("writeScope", []):
        if pattern not in allowed:
            problems.append("WRITE_SCOPE_NOT_IN_PROFILE:" + pattern)
        for guarded in profile["protected"]["globs"]:
            if patterns_may_overlap(pattern, guarded):
                problems.append("WRITE_SCOPE_OVERLAPS_PROTECTED:%s~%s" % (pattern, guarded))
    if "shell" in implement.get("extraTools", []):
        problems.append("SHELL_GRANT_REQUIRES_EXPLICIT_PROFILE_SUPPORT")
    return sorted(set(problems))
