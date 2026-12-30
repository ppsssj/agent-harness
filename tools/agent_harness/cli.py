"""Command line interface: evidence verify, telemetry normalize, telemetry summarize."""
import argparse
import json
import os
import sys
from datetime import date

from . import __version__, evidence, jsonutil, roles, telemetry
from .jsonutil import InputError

MAX_BUNDLE_BYTES = 4 * 1024 * 1024
INTERNAL_ERROR_EXIT = 70


def _read_file(path, limit, label):
    try:
        with open(path, "rb") as handle:
            data = handle.read(limit + 1)
    except OSError as exc:
        raise InputError("cannot read %s '%s': %s" % (label, path, exc.__class__.__name__))
    if len(data) > limit:
        raise InputError("%s '%s' is larger than %d bytes" % (label, path, limit))
    return data


def _dump(obj):
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False)


def _write_output(path, obj, forbidden_root=None):
    target = os.path.realpath(path)
    if forbidden_root is not None:
        root = os.path.realpath(forbidden_root)
        try:
            inside = os.path.normcase(os.path.commonpath([target, root])) == os.path.normcase(root)
        except ValueError:
            inside = False
        if inside:
            raise InputError("--output must not be inside the evidence root (the verifier never writes evidence)")
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(_dump(obj) + "\n")
    except OSError as exc:
        raise InputError("cannot write output '%s': %s" % (path, exc.__class__.__name__))


def _emit(args, obj, text):
    sys.stdout.write((_dump(obj) if args.report == "json" else text) + "\n")


# ------------------------------------------------------------------- renderers
def _verify_text(result):
    lines = ["Evidence verification: %s (exit %d)" % (result["status"], result["exitCode"])]
    if result["status"] == "INPUT_INVALID":
        lines.append("  error: %s" % result["error"])
        return "\n".join(lines)
    lines.append("  run %s | task %s | project %s | commit %s" % (result["runId"], result["taskId"], result["projectId"], result["commitSha"][:12]))
    for check in result["checks"]:
        if check["status"] == "PASS":
            continue
        lines.append("  [%s] %s %s: %s" % (check["status"], check["code"], check["id"], check["message"]))
        if "expected" in check or "actual" in check:
            lines.append("      expected=%s actual=%s" % (check.get("expected"), check.get("actual")))
    passed = sum(1 for c in result["checks"] if c["status"] == "PASS")
    lines.append("  checks: %d passed, %d not passed" % (passed, len(result["checks"]) - passed))
    for change in result["recomputed"]["changes"]:
        lines.append("  recomputed change: %s%% (%s, baseline median %s -> candidate median %s)" % (
            change["changePercent"], change["metric"], change["baselineMedian"], change["candidateMedian"]))
    for warning in result["warnings"]:
        lines.append("  warning: %s" % warning)
    return "\n".join(lines)


def _field_text(field):
    if field["status"] == "UNKNOWN":
        return "UNKNOWN (%s)" % field.get("reason")
    suffix = " %s" % field["currency"] if "currency" in field else ""
    return "%s%s [%s]" % (field["value"], suffix, field["status"])


def _normalize_text(record):
    lines = ["Telemetry record: %s/%s, %s, completeness %s, scope %s" % (record["provider"], record["host"], record["executionMode"], record["completeness"], record["usageScope"]),
             "  model: %s" % _field_text(record["model"])]
    for key in ("inputTokens", "cachedInputTokens", "cacheWriteTokens", "outputTokens", "reasoningTokens", "totalInputTokens", "durationMs",
                "billedCost", "listPriceEstimate", "hostReportedEstimate", "subscriptionUsage"):
        lines.append("  %-20s %s" % (key, _field_text(record[key])))
    for warning in record["warnings"]:
        lines.append("  warning: %s" % warning)
    return "\n".join(lines)


def _summary_text(summary):
    lines = ["Telemetry summary: %d record(s)" % summary["records"]]
    for group in summary["groups"]:
        lines.append("  %s / %s: %d record(s), %d incomplete" % (group["provider"], group["executionMode"], group["records"], group["incompleteRecords"]))
        for field in ("inputTokens", "cachedInputTokens", "cacheWriteTokens", "outputTokens", "totalInputTokens", "durationMs"):
            t = group["totals"][field]
            lines.append("    %-18s %-8s value=%s (%d/%d known)" % (field, t["status"], t["value"], t["knownRecords"], t["totalRecords"]))
        for kind in ("billedCost", "listPriceEstimate", "hostReportedEstimate", "subscriptionUsage"):
            c = group["costs"][kind]
            for b in c.get("buckets", []):
                lines.append("    %s: %s %s (%s, table %s %s, %d record(s))" % (kind, b["value"], b["currency"], b["basis"], b["priceTableId"], b["priceTableVersion"], b["records"]))
            if c["unknownRecords"]:
                lines.append("    %s: UNKNOWN for %d record(s)" % (kind, c["unknownRecords"]))
    lines.extend("  note: " + n for n in summary["notes"])
    return "\n".join(lines)


# -------------------------------------------------------------------- commands
def _cmd_verify(args):
    try:
        raw = _read_file(args.bundle, MAX_BUNDLE_BYTES, "bundle")
        bundle = jsonutil.loads(raw)
        evidence.validate_bundle(bundle)
        policy_obj = jsonutil.loads(_read_file(args.policy, MAX_BUNDLE_BYTES, "policy")) if args.policy else None
        policy = evidence.load_policy(policy_obj)
        root = args.evidence_root or os.path.dirname(os.path.abspath(args.bundle))
        result = evidence.verify(bundle, root, policy, args.expect_run_id, args.expect_commit)
        if args.output:
            _write_output(args.output, result, forbidden_root=root)
    except InputError as exc:
        result = evidence.input_invalid_result(str(exc))
    _emit(args, result, _verify_text(result))
    return result["exitCode"]


def _cmd_normalize(args):
    try:
        data = _read_file(args.input, telemetry.MAX_INPUT_BYTES, "input")
        table = telemetry.load_price_table(jsonutil.loads(_read_file(args.price_table, MAX_BUNDLE_BYTES, "price table"))) if args.price_table else None
        observed = None
        if args.observed_at:
            try:
                observed = date.fromisoformat(args.observed_at)
            except ValueError:
                raise InputError("--observed-at must be YYYY-MM-DD")
        record = telemetry.normalize(data, args.source_format, args.run_id, args.agent_role, args.execution_mode, table, observed, args.codex_usage)
        if args.output:
            _write_output(args.output, record)
    except InputError as exc:
        sys.stderr.write("telemetry normalize: input error: %s\n" % exc)
        return 2
    _emit(args, record, _normalize_text(record))
    if args.strict and record["completeness"] != "COMPLETE":
        return 3
    return 0


def _cmd_summarize(args):
    try:
        records = []
        for path in args.inputs:
            obj = jsonutil.loads(_read_file(path, telemetry.MAX_INPUT_BYTES, "record file"))
            records.extend(obj if isinstance(obj, list) else obj["records"] if isinstance(obj, dict) and "records" in obj else [obj])
        summary = telemetry.summarize(records)
        if args.output:
            _write_output(args.output, summary)
    except InputError as exc:
        sys.stderr.write("telemetry summarize: input error: %s\n" % exc)
        return 2
    _emit(args, summary, _summary_text(summary))
    return 0


# ----------------------------------------------------------------- host commands
HOST_EXIT = {"SUCCEEDED": 0, "FAILED": 1, "TIMED_OUT": 1, "CANCELLED": 1, "INVALID_OUTPUT": 1, "ERROR": 1, "BLOCKED": 5, "UNSUPPORTED": 6}


def _host_adapter(args):
    from .hosts.claude import ClaudeCodeAdapter
    from .hosts.codex import CodexAdapter
    from .hosts.fake import FakeAdapter, Scenario
    if args.host == "claude":
        return ClaudeCodeAdapter()
    if args.host == "codex":
        return CodexAdapter()
    scenario = Scenario()
    if args.scenario:
        spec = jsonutil.loads(_read_file(args.scenario, MAX_BUNDLE_BYTES, "scenario"))
        scenario = Scenario(stdout=spec.get("stdout", "").encode("utf-8"), stderr=spec.get("stderr", "").encode("utf-8"),
                            exit_code=spec.get("exitCode", 0))
    return FakeAdapter(scenario, flavor=args.flavor)


def _host_request(args, adapter_name):
    from .hosts import contract as c
    prompt = args.prompt
    if args.prompt_file:
        prompt = _read_file(args.prompt_file, 200_000, "prompt file").decode("utf-8")
    role_map = roles.load_roles()
    if args.role not in role_map:
        raise InputError("unknown role '%s'; known: %s" % (args.role, ", ".join(sorted(role_map))))
    policy = roles.policy_for(args.role, role_map, write_scope=tuple(args.write_scope or ()), approval_id=args.approval_id)
    if args.no_tools:  # minimal pilot policy: grant nothing; Codex then needs the explicit host_limited_ok acceptance
        policy = c.ExecutionPolicy(allow_tools=(), host_limited_ok=True, approval_id=args.approval_id)
    root = args.project_root
    if args.isolated_temp:
        import tempfile
        root = tempfile.mkdtemp(prefix="ah-host-")
    if not root:
        raise InputError("--project-root or --isolated-temp is required")
    return c.HostRequest(task_id=args.task_id, run_id=args.run_id, project_root=root, role=args.role, prompt=prompt or "",
                         timeout_s=args.timeout, policy=policy, model_preference=args.model, log_root=args.log_root)


def _cmd_host_plan(args):
    """Dry run: show exactly what would be executed and which gates would stop it. Never starts the host."""
    try:
        from .hosts import contract as c
        from .hosts import process
        adapter = _host_adapter(args)
        request = _host_request(args, adapter.name)
        c.validate_request(request)
        tail, unsupported = adapter.build_argv(request, request.project_root)
        env, forbidden = process.build_child_env()
        prefix = adapter.command_prefix()
        plan = {"host": adapter.name, "executable": os.path.basename(prefix[0]) if prefix else None, "argvTail": tail,
                "promptDelivery": "stdin (never in argv)", "cwd": "project_root (isolated temp dir when --isolated-temp)",
                "timeoutSeconds": request.timeout_s, "retries": 0, "unsupported": unsupported,
                "forbiddenEnvPresentButNotPassed": forbidden, "capabilities": adapter.capabilities,
                "gates": ["approval id required" if adapter.real and not request.policy.approval_id else "approval id present",
                          "subscription login verified by preflight (not run in plan)", "no API-key execution"]}
        if request.project_root and args.isolated_temp:
            import shutil
            shutil.rmtree(request.project_root, ignore_errors=True)
    except InputError as exc:
        sys.stderr.write("host plan: input error: %s\n" % exc)
        return 2
    sys.stdout.write(_dump(plan) + "\n")
    return 0 if not unsupported else 6


def _cmd_host_run(args):
    from .hosts import contract as c
    try:
        adapter = _host_adapter(args)
        if adapter.real and os.environ.get("AH_ALLOW_REAL_HOST_EXECUTION") != "1":
            sys.stderr.write("host run: refusing a real host without AH_ALLOW_REAL_HOST_EXECUTION=1 and --approval-id (BLOCKED)\n")
            return 5
        request = _host_request(args, adapter.name)
        result = adapter.run(request)
    except InputError as exc:
        sys.stderr.write("host run: input error: %s\n" % exc)
        return 2
    finally:
        if getattr(args, "isolated_temp", False) and "request" in locals():
            import shutil
            shutil.rmtree(request.project_root, ignore_errors=True)
    if args.report == "json":
        sys.stdout.write(_dump(result) + "\n")
    else:
        sys.stdout.write("Host run: %s on %s (role %s), exit %s, %s\n  reasons: %s\n  telemetry: %s\n  result file: %s\n" % (
            result["executionStatus"], result["host"], result["role"], result["exitCode"],
            "timed out" if result["timedOut"] else "within time", ", ".join(result["failureReasons"]) or "-",
            result["telemetryStatus"], result["resultPath"] or "(no log root)"))
    return HOST_EXIT[result["executionStatus"]]


def _cmd_host_roles(args):
    try:
        role_map = roles.load_roles()
    except InputError as exc:
        sys.stderr.write("host roles: %s\n" % exc)
        return 2
    if args.report == "json":
        sys.stdout.write(_dump(role_map) + "\n")
        return 0
    for name, role in role_map.items():
        sys.stdout.write("%s: host=%s tools=%s write=%s\n" % (name, role["usesHost"], ",".join(role["tools"]) or "-", "scoped" if role["writeScope"] else "none"))
        for prop, level in role["enforcement"].items():
            sys.stdout.write("    %-26s %s\n" % (prop, level))
    return 0


def _cmd_completion(args):
    try:
        verification = jsonutil.loads(_read_file(args.verification, MAX_BUNDLE_BYTES, "verification result"))
        hosts = [jsonutil.loads(_read_file(p, MAX_BUNDLE_BYTES, "host result")) for p in args.host_result or []]
    except InputError as exc:
        sys.stderr.write("completion: input error: %s\n" % exc)
        return 2
    decision = roles.decide_completion(verification, args.expect_run_id, args.review_verdict, not args.no_review_required, hosts)
    sys.stdout.write(_dump(decision) + "\n")
    return 0 if decision["state"] == "COMPLETE" else 1


def build_parser():
    parser = argparse.ArgumentParser(prog="ah", description="agent-harness evidence verifier and telemetry normalizer (AH-02)")
    parser.add_argument("--version", action="version", version="agent-harness tools %s" % __version__)
    top = parser.add_subparsers(dest="group", required=True)

    ev = top.add_parser("evidence", help="evidence verification").add_subparsers(dest="command", required=True)
    v = ev.add_parser("verify", help="verify a structured evidence bundle")
    v.add_argument("bundle")
    v.add_argument("--evidence-root", help="directory evidence paths resolve under (default: the bundle's directory)")
    v.add_argument("--policy", help="ah.policy.v1 JSON file")
    v.add_argument("--expect-run-id", help="runId supplied by the caller, independent of the bundle")
    v.add_argument("--expect-commit", help="commit SHA supplied by the caller, independent of the bundle")
    v.add_argument("--report", choices=("text", "json"), default="text")
    v.add_argument("--output", help="also write the JSON result here (never inside the evidence root)")
    v.set_defaults(func=_cmd_verify)

    tl = top.add_parser("telemetry", help="usage telemetry").add_subparsers(dest="command", required=True)
    n = tl.add_parser("normalize", help="normalize Claude Code JSON or Codex JSONL output")
    n.add_argument("--input", required=True)
    n.add_argument("--source-format", choices=("auto", "claude-json", "codex-jsonl"), default="auto")
    n.add_argument("--price-table", help="ah.price-table.v1 JSON file (no prices are built in)")
    n.add_argument("--observed-at", help="YYYY-MM-DD of the run, to check price table validity")
    n.add_argument("--run-id")
    n.add_argument("--agent-role")
    n.add_argument("--execution-mode", choices=telemetry.EXECUTION_MODES, default="unknown", help="declared by the caller; the sources do not say")
    n.add_argument("--codex-usage", choices=("incremental", "cumulative"), default="incremental", help="assumption for repeated turn.completed events")
    n.add_argument("--strict", action="store_true", help="exit 3 when the source log is incomplete")
    n.add_argument("--report", choices=("text", "json"), default="text")
    n.add_argument("--output", help="write the normalized record (JSON) here")
    n.set_defaults(func=_cmd_normalize)

    s = tl.add_parser("summarize", help="summarize normalized records")
    s.add_argument("inputs", nargs="+")
    s.add_argument("--report", choices=("text", "json"), default="text")
    s.add_argument("--output")
    s.set_defaults(func=_cmd_summarize)

    host = top.add_parser("host", help="host adapters and role contracts").add_subparsers(dest="command", required=True)
    for name, func in (("plan", _cmd_host_plan), ("run", _cmd_host_run)):
        h = host.add_parser(name, help="dry-run the execution plan" if name == "plan" else "run one host invocation (real hosts need approval)")
        h.add_argument("--host", choices=("claude", "codex", "fake"), required=True)
        h.add_argument("--flavor", choices=("claude", "codex"), default="claude", help="fake host: which output format to emulate")
        h.add_argument("--scenario", help="fake host: JSON file with stdout, stderr, exitCode")
        h.add_argument("--role", default="reviewer")
        h.add_argument("--task-id", default="task-1")
        h.add_argument("--run-id", default="run-1")
        h.add_argument("--project-root")
        h.add_argument("--isolated-temp", action="store_true", help="run in a fresh empty temporary directory")
        h.add_argument("--no-tools", action="store_true", help="grant no tools (minimal pilot policy)")
        h.add_argument("--write-scope", action="append", help="implementer only: relative glob (repeatable)")
        h.add_argument("--prompt")
        h.add_argument("--prompt-file")
        h.add_argument("--timeout", type=float, default=60)
        h.add_argument("--model")
        h.add_argument("--approval-id")
        h.add_argument("--log-root")
        h.add_argument("--report", choices=("text", "json"), default="text")
        h.set_defaults(func=func)
    r = host.add_parser("roles", help="print role contracts and the enforcement matrix")
    r.add_argument("--report", choices=("text", "json"), default="text")
    r.set_defaults(func=_cmd_host_roles)
    ctx = top.add_parser("context", help="context pack helpers (AH-18)").add_subparsers(dest="command", required=True)
    cr = ctx.add_parser("resume", help="print the resume context for work left on disk by a stopped run (file list and hashes, no file text)")
    cr.add_argument("--project", required=True)
    cr.add_argument("--changed", nargs="+", required=True, help="project-relative paths already changed")
    cr.add_argument("--base", default="HEAD")
    cr.add_argument("--remaining", help="what is left to do")
    cr.add_argument("--report", choices=("text", "json"), default="text")
    cr.set_defaults(func=_cmd_context_resume)
    cp = ctx.add_parser("plan", help="show what a context pack would contain after shaping, with its estimated size (no model call)")
    cp.add_argument("--project", required=True)
    cp.add_argument("--files", nargs="+", required=True, help="entries: path, path#La-Lb, path#sym=Name")
    cp.add_argument("--optimize", action="store_true")
    cp.add_argument("--max-bytes", type=int, default=48000)
    cp.add_argument("--max-file-bytes", type=int, default=16000)
    cp.set_defaults(func=_cmd_context_plan)
    from .workflow import cli_workflow
    cli_workflow.register(top)
    from . import profile_cli
    profile_cli.register(top)
    comp = top.add_parser("completion", help="deterministic completion gate")
    comp.add_argument("--verification", required=True, help="verification result JSON from `evidence verify --report json`")
    comp.add_argument("--expect-run-id", required=True)
    comp.add_argument("--review-verdict", choices=roles.REVIEW_VERDICTS)
    comp.add_argument("--no-review-required", action="store_true")
    comp.add_argument("--host-result", action="append")
    comp.set_defaults(func=_cmd_completion)
    return parser


def _cmd_context_resume(args):
    from . import contextpack
    text, manifest = contextpack.resume_pack(args.project, args.changed, args.base, args.remaining)
    print(json.dumps(manifest, indent=2) if args.report == "json" else text, end="" if args.report == "text" else "\n")
    return 0


def _cmd_context_plan(args):
    from . import contextpack
    files, notes = contextpack.optimize_files(args.project, args.files) if args.optimize else (list(args.files), [])
    _, manifest = contextpack.build_pack(args.project, files, args.max_bytes, args.max_file_bytes)
    print(json.dumps({"files": files, "notes": notes, "bytes": manifest["bytes"], "estimatedTokens": manifest["estimatedTokens"], "estimate": True,
                      "omitted": manifest["omitted"]}, indent=2))
    return 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # never let an unexpected crash look like a FAILED verdict (exit 1)
        sys.stderr.write("internal error (%s); no verdict was produced\n" % exc.__class__.__name__)
        return INTERNAL_ERROR_EXIT


if __name__ == "__main__":
    sys.exit(main())
