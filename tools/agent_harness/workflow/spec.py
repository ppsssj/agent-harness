"""Workflow specification (ah.workflow.v1): what to run, with which limits, and what must be approved."""
import fnmatch
import hashlib
import os
import re
from decimal import Decimal
from dataclasses import dataclass, field
from typing import Optional, Tuple

from ..jsonutil import InputError
from .budget import Budget, parse_budget
from .ledger import canonical

SPEC_VERSION = "ah.workflow.v1"
ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
DIGEST_RE = re.compile(r"^[0-9a-f]{64}$")
HOSTS = ("claude", "codex", "fake")
# Actions the controller can gate. It has no code path that performs any of them: it can only refuse to
# proceed until a matching approval exists, and whoever performs the action afterwards is outside its control.
GATE_ACTIONS = ("merge_main", "deploy_release", "privilege_escalation", "system_config_change", "paid_api_call",
                "credential_change", "git_history_rewrite", "write_outside_scope", "host_run", "rerun_interrupted_step")
GATE_POINTS = ("implement", "complete")


@dataclass(frozen=True)
class Spec:
    task_id: str
    run_id: str
    project_id: str
    project_root: str
    commit_sha: str
    commit_check: str
    host: str
    plan_enabled: bool
    plan_prompt: str
    implement_prompt: str
    write_scope: Tuple[str, ...]
    extra_tools: Tuple[str, ...]
    review_mode: str
    review_skip_globs: Tuple[str, ...]
    bundle: Optional[str]
    evidence_root: Optional[str]
    policy_path: Optional[str]
    required_policy_digest: Optional[str]
    budget: Budget
    host_timeout: float
    gates: Tuple[Tuple[str, str, str], ...]
    log_root: Optional[str]
    digest: str = field(default="")
    hosts: Tuple[Tuple[str, str], ...] = ()          # role -> host overrides
    checks_profile: Optional[str] = None             # trusted profile that supplies the verification commands and policy
    checks_digest: Optional[str] = None
    checks_output: Optional[str] = None              # where the runner writes evidence: outside the project
    context_files: Tuple[str, ...] = ()              # context pack: files the controller shows the implementer up front
    context_max_bytes: int = 48000
    context_max_file_bytes: int = 16000
    claude_stream: bool = False                      # ask Claude Code for stream-json so the trace summary has per-turn data
    review_require_globs: Tuple[str, ...] = ()       # review mode "risk": any match makes the review mandatory
    review_min_changed_lines: Optional[int] = None
    review_test_globs: Tuple[str, ...] = ()
    context_retry: str = "excerpts"                  # retry context: "excerpts" (error locations, whole files as a fallback) or "full" (the whole pack again)
    context_excerpt_lines: int = 20
    context_stable_first: bool = True                # files the step may write go last in the pack, so the unchanged prefix is identical between attempts
    context_optimize: bool = False                   # AH-18: resolve path#sym=Name, merge overlapping ranges, drop ranges inside whole-file entries


def _obj(value, where, allowed, required=()):
    if not isinstance(value, dict):
        raise InputError("%s must be an object" % where)
    extra, missing = set(value) - set(allowed), [k for k in required if k not in value]
    if extra or missing:
        raise InputError("%s: unknown fields %s, missing fields %s" % (where, sorted(extra), missing))
    return value


def _text(value, where, limit=50_000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\x00" in value:
        raise InputError("%s must be a non-empty string" % where)
    return value


def _plain(obj, key=None):
    """JSON numbers arrive as Decimal; make them ints/floats (maxCost stays an exact decimal string)."""
    if isinstance(obj, dict):
        return {k: _plain(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_plain(v, key) for v in obj]
    if isinstance(obj, Decimal):
        if key == "maxCost":
            return format(obj, "f")
        return int(obj) if obj == obj.to_integral_value() and abs(obj) < 10 ** 15 else float(obj)
    return obj


def load_spec(raw):
    raw = _plain(raw)
    top = _obj(raw, "spec", ("schemaVersion", "taskId", "runId", "projectId", "projectRoot", "commit", "host", "steps", "verify",
                             "budget", "hostTimeoutSeconds", "gates", "logRoot", "hosts", "checks", "context", "claudeStream", "routing"),
               ("schemaVersion", "taskId", "runId", "projectId", "projectRoot", "commit", "host", "steps"))
    if top["schemaVersion"] != SPEC_VERSION:
        raise InputError("schemaVersion must be '%s'" % SPEC_VERSION)
    for key in ("taskId", "runId", "projectId"):
        if not isinstance(top[key], str) or not ID_RE.match(top[key]):
            raise InputError("%s must match %s" % (key, ID_RE.pattern))
    root = top["projectRoot"]
    if not isinstance(root, str) or not os.path.isdir(root):
        raise InputError("projectRoot must be an existing directory")
    commit = _obj(top["commit"], "commit", ("sha", "check"), ("sha",))
    if not isinstance(commit["sha"], str) or not SHA_RE.match(commit["sha"]):
        raise InputError("commit.sha must be 40 or 64 lowercase hex characters")
    check = commit.get("check", "git")
    if check not in ("git", "none"):
        raise InputError("commit.check must be git or none")
    if top["host"] not in HOSTS:
        raise InputError("host must be one of %s" % ", ".join(HOSTS))
    steps = _obj(top["steps"], "steps", ("plan", "implement", "review"), ("implement",))
    plan = _obj(steps.get("plan", {"enabled": False}), "steps.plan", ("enabled", "prompt"))
    plan_enabled = bool(plan.get("enabled", False))
    plan_prompt = _text(plan["prompt"], "steps.plan.prompt") if plan_enabled else ""
    impl = _obj(steps["implement"], "steps.implement", ("prompt", "writeScope", "extraTools"), ("prompt", "writeScope"))
    scope = impl["writeScope"]
    if not isinstance(scope, list) or not scope or not all(isinstance(p, str) for p in scope):
        raise InputError("steps.implement.writeScope must be a non-empty list of relative globs")
    for pattern in scope:
        parts = pattern.replace(chr(92), "/").split("/")
        if pattern.startswith(("/", chr(92))) or ":" in pattern or ".." in parts:
            raise InputError("writeScope pattern %r must be relative and stay inside the project" % pattern)
    extra_tools = impl.get("extraTools", [])
    if not isinstance(extra_tools, list) or any(t not in ("shell",) for t in extra_tools):
        raise InputError("steps.implement.extraTools may only contain 'shell'")
    review = _obj(steps.get("review", {}), "steps.review", ("mode", "skipGlobs", "requireGlobs", "minChangedLines", "testGlobs"))
    mode = review.get("mode", "conditional")
    if mode not in ("conditional", "always", "never", "risk"):
        raise InputError("steps.review.mode must be conditional, always, never, or risk")
    require = review.get("requireGlobs", [])
    tests = review.get("testGlobs", [])
    min_lines = review.get("minChangedLines")
    for label, value in (("requireGlobs", require), ("testGlobs", tests)):
        if not isinstance(value, list) or not all(isinstance(p, str) and p for p in value):
            raise InputError("steps.review.%s must be a list of globs" % label)
    if min_lines is not None and (type(min_lines) is not int or min_lines < 1):
        raise InputError("steps.review.minChangedLines must be an integer >= 1")
    if mode == "risk" and not (require or tests or min_lines):
        raise InputError("steps.review.mode risk needs at least one trigger (requireGlobs, testGlobs or minChangedLines); otherwise use always")
    if mode != "risk" and (require or tests or min_lines):
        raise InputError("requireGlobs, testGlobs and minChangedLines only apply to steps.review.mode risk")
    skip = review.get("skipGlobs", [])
    if not isinstance(skip, list) or not all(isinstance(p, str) for p in skip):
        raise InputError("steps.review.skipGlobs must be a list of globs")
    ctx = _obj(top.get("context", {}), "context", ("files", "maxBytes", "maxFileBytes", "retry", "excerptLines", "stableFirst", "optimize"))
    ctx_retry, ctx_lines, ctx_stable = ctx.get("retry", "excerpts"), ctx.get("excerptLines", 20), ctx.get("stableFirst", True)
    if ctx_retry not in ("excerpts", "full") or type(ctx_lines) is not int or not 5 <= ctx_lines <= 100 or type(ctx_stable) is not bool:
        raise InputError("context.retry must be excerpts or full, context.excerptLines an integer from 5 to 100, context.stableFirst a boolean")
    if type(ctx.get("optimize", False)) is not bool:
        raise InputError("context.optimize must be a boolean")
    ctx_files = ctx.get("files", [])
    if not isinstance(ctx_files, list) or not all(isinstance(p, str) for p in ctx_files) or len(ctx_files) > 40:
        raise InputError("context.files must be a list of at most 40 relative paths")
    for pattern in ctx_files:
        parts = pattern.replace(chr(92), "/").split("/")
        if pattern.startswith(("/", chr(92))) or ":" in pattern or ".." in parts or not pattern:
            raise InputError("context.files entry %r must be a relative path inside the project" % pattern)
    ctx_max, ctx_file_max = ctx.get("maxBytes", 48000), ctx.get("maxFileBytes", 16000)
    if any(type(v) is not int or not 1000 <= v <= 400000 for v in (ctx_max, ctx_file_max)):
        raise InputError("context.maxBytes and context.maxFileBytes must be integers between 1000 and 400000")
    stream = top.get("claudeStream", False)
    if type(stream) is not bool:
        raise InputError("claudeStream must be a boolean")
    if parse_budget(top.get("budget")).enforce_stream_input and not stream:
        raise InputError("budget.enforceStreamInput needs claudeStream (the cap is read from the stream)")
    routing = _obj(top.get("routing", {}), "routing", ("mode",))
    if "mode" in routing:
        from . import routing as routing_mod
        routing_mod.validate_mode(routing["mode"], mode, top.get("checks") is not None, parse_budget(top.get("budget")).max_retries,
                                  parse_budget(top.get("budget")).on_unknown_usage)
    checks = top.get("checks")
    verify = _obj(top.get("verify", {}), "verify", ("bundle", "evidenceRoot", "policy", "requiredPolicyDigest"), () if checks else ("bundle",))
    bundle = _text(verify["bundle"], "verify.bundle", 1000) if "bundle" in verify else None
    if checks is None and bundle is None:
        raise InputError("verify.bundle is required when no checks section is given")
    hosts = top.get("hosts", {})
    if not isinstance(hosts, dict) or any(r not in ("planner", "implementer", "reviewer", "reporter") or h not in HOSTS for r, h in hosts.items()):
        raise InputError("hosts must map planner/implementer/reviewer/reporter to claude, codex, or fake")
    checks_profile = checks_digest = checks_output = None
    if checks is not None:
        c = _obj(checks, "checks", ("profile", "profileDigest", "outputRoot"), ("profile", "profileDigest", "outputRoot"))
        for key in ("profile", "outputRoot"):
            if not isinstance(c[key], str) or not os.path.isabs(c[key]):
                raise InputError("checks.%s must be an absolute path" % key)
        if not isinstance(c["profileDigest"], str) or not DIGEST_RE.match(c["profileDigest"]):
            raise InputError("checks.profileDigest must be a SHA-256 hex digest supplied by the project owner")
        root_abs = os.path.abspath(root)

        def within(path, parent):
            try:
                return os.path.commonpath([os.path.abspath(path), parent]) == parent
            except ValueError:
                return False
        for key in ("profile", "outputRoot"):
            if within(c[key], root_abs) or within(root_abs, os.path.abspath(c[key])):
                raise InputError("checks.%s must lie outside the project: the implementing agent must not be able to write it" % key)
        checks_profile, checks_digest, checks_output = c["profile"], c["profileDigest"], c["outputRoot"]
    policy = verify.get("policy")
    if policy is not None:
        _text(policy, "verify.policy", 1000)
        abs_policy = os.path.abspath(policy if os.path.isabs(policy) else os.path.join(root, policy))
        try:
            inside = os.path.commonpath([abs_policy, os.path.abspath(root)]) == os.path.abspath(root)
        except ValueError:
            inside = False
        if inside:
            rel = os.path.relpath(abs_policy, root).replace(os.sep, "/")
            if any(fnmatch.fnmatchcase(rel, p) for p in scope):
                raise InputError("the verification policy lies inside the implementer's write scope; the party being verified must not be able to change it")
    pinned = verify.get("requiredPolicyDigest")
    if pinned is not None and (not isinstance(pinned, str) or not DIGEST_RE.match(pinned)):
        raise InputError("verify.requiredPolicyDigest must be a SHA-256 hex digest")
    timeout = top.get("hostTimeoutSeconds", 60)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 1 <= timeout <= 600:
        raise InputError("hostTimeoutSeconds must be between 1 and 600")
    gates = []
    for index, gate in enumerate(top.get("gates", [])):
        g = _obj(gate, "gates[%d]" % index, ("action", "target", "before"), ("action", "target", "before"))
        if g["action"] not in GATE_ACTIONS or g["before"] not in GATE_POINTS or not isinstance(g["target"], str) or not g["target"]:
            raise InputError("gates[%d] needs a known action, a target, and before in %s" % (index, GATE_POINTS))
        gates.append((g["action"], g["target"], g["before"]))
    log_root = top.get("logRoot")
    digest = hashlib.sha256(canonical(top)).hexdigest()
    return Spec(top["taskId"], top["runId"], top["projectId"], os.path.abspath(root), commit["sha"], check, top["host"], plan_enabled,
                plan_prompt, _text(impl["prompt"], "steps.implement.prompt"), tuple(scope), tuple(extra_tools), mode, tuple(skip), bundle,
                verify.get("evidenceRoot"), policy, pinned, parse_budget(top.get("budget")), float(timeout), tuple(gates), log_root, digest,
                tuple(sorted(hosts.items())), checks_profile, checks_digest, checks_output, tuple(ctx_files), ctx_max, ctx_file_max, stream,
                tuple(require), min_lines, tuple(tests), ctx_retry, ctx_lines, ctx_stable, bool(ctx.get("optimize", False)))
