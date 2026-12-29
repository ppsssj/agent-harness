"""Command line interface: evidence verify, telemetry normalize, telemetry summarize."""
import argparse
import json
import os
import sys
from datetime import date

from . import __version__, evidence, jsonutil, telemetry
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
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:  # never let an unexpected crash look like a FAILED verdict (exit 1)
        sys.stderr.write("internal error (%s); no verdict was produced\n" % exc.__class__.__name__)
        return INTERNAL_ERROR_EXIT


if __name__ == "__main__":
    sys.exit(main())
