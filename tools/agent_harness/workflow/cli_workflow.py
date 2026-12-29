"""`ah workflow ...` commands."""
import json
import os
import sys

from .. import jsonutil
from ..jsonutil import InputError
from . import controller as ctl
from . import fakehost, spec as specmod

MAX_FILE = 4 * 1024 * 1024
EXIT = {"COMPLETED": 0, "FAILED": 1, "APPROVAL_REQUIRED": 3, "INTERRUPTED": 4, "BLOCKED": 5, "PENDING": 5}


def _read_json(path, label):
    try:
        with open(path, "rb") as handle:
            data = handle.read(MAX_FILE + 1)
    except OSError as exc:
        raise InputError("cannot read %s '%s': %s" % (label, path, exc.__class__.__name__))
    if len(data) > MAX_FILE:
        raise InputError("%s is larger than %d bytes" % (label, MAX_FILE))
    return jsonutil.loads(data)


def _dump(obj):
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False)


def _controller(args, spec_obj):
    """Build the controller. Each role may use its own host: fake (scripted), claude, or codex."""
    from ..hosts.claude import ClaudeCodeAdapter
    from ..hosts.codex import CodexAdapter
    hosts = {spec_obj.get("host")} | set((spec_obj.get("hosts") or {}).values()) if isinstance(spec_obj, dict) else set()
    script = _read_json(args.fake_script, "fake script") if args.fake_script else {}
    fake_factory = fakehost.make_factory(script)
    real = {"claude": ClaudeCodeAdapter, "codex": CodexAdapter}

    def factory(role, index, spec):
        host = dict(spec.hosts).get(role, spec.host)
        if host == "fake":
            return fake_factory(role, index, spec)
        adapter = real[host]()
        if host == "claude":
            adapter.stream = spec.claude_stream
        return adapter

    # a fake that pretends to be real still needs approvals; real CLIs additionally need both operator keys
    allowed = hosts <= {"fake"} or (bool(args.allow_real_hosts) and os.environ.get("AH_ALLOW_REAL_HOST_EXECUTION") == "1")
    return ctl.Controller(args.state_root, factory, real_hosts_allowed=allowed)


def _finish(args, out):
    if args.report == "json":
        sys.stdout.write(_dump(out) + "\n")
    else:
        sys.stdout.write("Workflow %s: %s%s\n" % (out.get("runId"), out.get("state"), " (refused)" if out.get("refused") else ""))
        if out.get("reasons"):
            sys.stdout.write("  reasons: %s\n" % ", ".join(out["reasons"]))
        if out.get("pendingApproval"):
            p = out["pendingApproval"]
            sys.stdout.write("  approval needed: %s on %s\n  approve with: workflow approve %s --digest %s --approver <name>\n" % (p["action"], p["target"], out["runId"], p["digest"]))
        if "agentCalls" in out:
            sys.stdout.write("  agent calls: %s, retries: %s\n" % (out["agentCalls"], out["retries"]))
    return EXIT.get(out.get("state"), 5)


def cmd_plan(args):
    try:
        raw = _read_json(args.spec, "spec")
        spec = specmod.load_spec(raw)
        controller = ctl.Controller(args.state_root, lambda *a: None)
        _, digest = controller._load_policy(spec)
        head = None if spec.commit_check == "none" else controller.git_head(spec.project_root)
    except InputError as exc:
        sys.stderr.write("workflow plan: input error: %s\n" % exc)
        return 2
    steps = (["PLANNING"] if spec.plan_enabled else []) + ["IMPLEMENTING", "REVIEWING (%s)" % spec.review_mode, "VERIFYING", "COMPLETED"]
    plan = {"runId": spec.run_id, "taskId": spec.task_id, "host": spec.host, "states": ["PENDING"] + steps,
            "budget": spec.budget.to_dict(), "hostTimeoutSeconds": spec.host_timeout, "writeScope": list(spec.write_scope),
            "policyDigest": digest, "policyPinnedByOperator": spec.required_policy_digest is not None,
            "commit": {"expected": spec.commit_sha, "check": spec.commit_check, "gitHeadNow": head, "matches": None if head is None else head == spec.commit_sha},
            "hosts": {"default": spec.host, "perRole": dict(spec.hosts)},
            "checks": None if not spec.checks_profile else {"profileDigest": spec.checks_digest, "evidenceRoot": spec.checks_output},
            "approvalsNeeded": [{"action": "host_run", "target": {"claude": "claude-code", "codex": "codex-cli"}[h]} for h in sorted(({spec.host} | {x for _, x in spec.hosts}) - {"fake"})]
            + [{"action": a, "target": t, "before": b} for a, t, b in spec.gates],
            "notes": ["Nothing was executed.", "COMPLETED requires a fresh VERIFIED verifier result for this run id and commit, produced by the controller."]}
    sys.stdout.write(_dump(plan) + "\n")
    return 0


def _profile_gate(args, raw):
    """If --profile is given, refuse specs that let the agent weaken what 'verified' means."""
    if not getattr(args, "profile", None):
        return []
    from .. import profile_cli, profile as prof
    return prof.check_workflow_spec(profile_cli.load(args.profile), raw, getattr(args, "profile_digest", None))


def _with_spec(args, action):
    try:
        raw = _read_json(args.spec, "spec")
        problems = _profile_gate(args, raw)
        if problems:
            sys.stderr.write("workflow %s: refused by the project profile: %s\n" % (action, ", ".join(problems)))
            return 5
        controller = _controller(args, raw)
        out = getattr(controller, action)(raw)
    except InputError as exc:
        sys.stderr.write("workflow %s: input error: %s\n" % (action, exc))
        return 2
    return _finish(args, out)


def cmd_run(args):
    return _with_spec(args, "run")


def cmd_resume(args):
    return _with_spec(args, "resume")


def _simple(args, action, *extra):
    controller = ctl.Controller(args.state_root, lambda *a: None)
    return _finish(args, getattr(controller, action)(*extra))


def cmd_status(args):
    controller = ctl.Controller(args.state_root, lambda *a: None)
    out = controller.status(args.run_id)
    if args.report == "json":
        sys.stdout.write(_dump(out) + "\n")
    else:
        sys.stdout.write("Run %s: %s\n  reasons: %s\n  agent calls: %s, retries: %s, events: %s\n  pending approval: %s\n" % (
            out["runId"], out["state"], ", ".join(out.get("reasons") or []) or "-", out.get("agentCalls"), out.get("retries"), out.get("events"),
            out.get("pendingApproval") or "-"))
    return 0 if not out.get("refused") else 5


def cmd_usage(args):
    from . import usage_report
    from .ledger import Ledger
    ledger = Ledger(args.state_root, args.run_id)
    if not ledger.exists():
        sys.stdout.write(_dump({"runId": args.run_id, "refused": True, "reasons": ["RUN_NOT_FOUND"]}) + "\n")
        return 5
    sys.stdout.write(_dump(usage_report.usage_report(ledger.read())) + "\n")
    return 0


def cmd_cancel(args):
    out = ctl.Controller(args.state_root, lambda *a: None).cancel(args.run_id)
    sys.stdout.write(_dump(out) + "\n")
    return 5 if out.get("refused") else 0


def cmd_approve(args):
    out = ctl.Controller(args.state_root, lambda *a: None).approve(args.run_id, args.digest, args.approver, args.note or "", args.deny)
    sys.stdout.write(_dump(out) + "\n")
    return 5 if out.get("refused") else 0


def register(top):
    group = top.add_parser("workflow", help="workflow controller (plan, run, status, resume, cancel, approve)").add_subparsers(dest="command", required=True)

    def common(p, spec=False):
        p.add_argument("--state-root", required=True, help="directory holding run ledgers (keep it outside the project the agents can write)")
        p.add_argument("--report", choices=("text", "json"), default="text")
        if spec:
            p.add_argument("spec")
            p.add_argument("--fake-script", help="host fake: scripted scenarios")
            p.add_argument("--allow-real-hosts", action="store_true", help="second key for real hosts; AH_ALLOW_REAL_HOST_EXECUTION=1 is also required")
            p.add_argument("--profile", help="project profile (ah.profile.v1); the spec is refused if it would weaken verification")
            p.add_argument("--profile-digest", help="profile digest supplied by the project owner, independent of the profile file")

    for name, func, needs_spec in (("plan", cmd_plan, True), ("run", cmd_run, True), ("resume", cmd_resume, True)):
        p = group.add_parser(name)
        common(p, needs_spec)
        p.set_defaults(func=func)
    for name, func in (("status", cmd_status), ("cancel", cmd_cancel), ("usage", cmd_usage)):
        p = group.add_parser(name)
        common(p)
        p.add_argument("run_id")
        p.set_defaults(func=func)
    p = group.add_parser("approve")
    common(p)
    p.add_argument("run_id")
    p.add_argument("--digest", required=True, help="request digest shown by `workflow status`")
    p.add_argument("--approver", required=True, help="free text, recorded unverified")
    p.add_argument("--note")
    p.add_argument("--deny", action="store_true")
    p.set_defaults(func=cmd_approve)
