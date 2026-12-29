#!/usr/bin/env python3
"""One independent Claude Code review of a committed change, with the AH-08 review-completeness gate applied first. At most ONE real call.

Usage: AH_ALLOW_REAL_HOST_EXECUTION=1 python run_review.py --clone DIR --base SHA --head SHA --out DIR --ledger FILE [--timeout 300]
The clone must be clean and at --head. The reviewer is read-only (Read, Grep, Glob), runs in a fresh session and receives the controller-computed
diff plus the full text of every new file, never an implementer's narrative. Exit codes: 0 reviewed, 3 review input incomplete (no call made),
4 budget refused (no call made), 1 the call did not produce a usable verdict.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "tools")))
import budget_ledger  # noqa: E402
import review_task  # noqa: E402
import importlib.util  # noqa: E402
from sampling import SamplingAdapter  # noqa: E402
from agent_harness import contextpack, roles, trace  # noqa: E402
from agent_harness.hosts import contract as hc, process  # noqa: E402
from agent_harness.workflow import usage_report  # noqa: E402
from agent_harness.workflow.controller import VERDICT_RE  # noqa: E402


def git(clone, *args):
    return subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True, check=True).stdout.strip()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clone", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--head", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--step-token-cap", type=int, default=60000, help="stream-monitored input-side cap for this call")
    ap.add_argument("--review-task-file", help="a Python file defining REVIEW_TASK and EVIDENCE_TEXT (default: the frozen PR #82 request)")
    ap.add_argument("--label", default="pr82-review")
    ap.add_argument("--diff-limit", type=int, default=24000, help="characters of unified diff given to the reviewer; a larger diff is refused as incomplete, never cut silently")
    args = ap.parse_args(argv)
    task_text, evidence_text = review_task.REVIEW_TASK, "deterministic checks passed on this exact tree: format, lint, typecheck, the full unit suite (3,298 tests) and a hidden acceptance test (11 of 11); the continuous integration of the pull request also passed"
    if args.review_task_file:
        spec = importlib.util.spec_from_file_location("review_task_alt", args.review_task_file)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        task_text, evidence_text = module.REVIEW_TASK, module.EVIDENCE_TEXT
    clone, out = os.path.abspath(args.clone), os.path.abspath(args.out)
    if git(clone, "rev-parse", "HEAD") != args.head or git(clone, "status", "--porcelain"):
        raise SystemExit("the clone must be clean and at --head")
    os.makedirs(out)
    changed = [p for p in git(clone, "diff", "--name-only", args.base, args.head).splitlines() if p]
    body, info = contextpack.review_pack(clone, changed, max_bytes=80000, max_file_bytes=60000, base=args.base, diff_limit=args.diff_limit)
    covered = [p for p in changed if body and ("diff --git a/%s b/%s" % (p, p)) in body]
    gate = {"changed": changed, "covered": covered, "missing": info["missing"], "diffTruncated": info["diffTruncated"], "packBytes": len(body.encode("utf-8")) if body else 0,
            "redactions": info["redactions"], "complete": bool(body) and sorted(covered) == sorted(changed) and not info["missing"] and not info["diffTruncated"]}
    with open(os.path.join(out, "review-gate.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(gate, indent=2) + "\n")
    if not gate["complete"]:
        print(json.dumps({"state": "BLOCKED", "reasons": ["REVIEW_CONTEXT_INCOMPLETE"], "gate": gate}, indent=2))
        return 3
    if os.environ.get("AH_ALLOW_REAL_HOST_EXECUTION") != "1":
        raise SystemExit("set AH_ALLOW_REAL_HOST_EXECUTION=1 to allow the one real call")
    ok, why = budget_ledger.may_start(args.ledger, need_tokens=20000)
    if not ok:
        print(json.dumps({"state": "BLOCKED", "reasons": [why]}))
        return 4
    env, forbidden = process.build_child_env()
    if forbidden:
        raise SystemExit("credential environment variables are present; refusing")
    prompt = roles.build_reviewer_prompt(task_text, changed, evidence_text,
                                         diff_text=body, redactions=info["redactions"])
    adapter = SamplingAdapter()
    policy = roles.policy_for("reviewer", approval_id="approval-ah09-review-owner-chat", max_input_tokens=min(args.step_token_cap, budget_ledger.remaining(args.ledger)["tokens"]))
    request = hc.HostRequest(task_id="ah-%s" % args.label, run_id="ah-%s-1" % args.label, project_root=clone, role="reviewer", prompt=prompt, timeout_s=float(args.timeout),
                             policy=policy, log_root=os.path.join(out, "host-logs"))
    result = adapter.run(request)
    slim = {k: result.get(k) for k in ("executionStatus", "exitCode", "failureReasons", "policyViolations", "changedPaths", "telemetry", "telemetryStatus", "resultPath", "timedOut",
                                       "cancelled", "unsupported")}
    slim.update(role="reviewer", step="review", durationMs=(result.get("durationMs") or {}).get("value"), promptBytes=len(prompt.encode("utf-8")), host=adapter.name)
    stdout_path = result.get("stdoutPath")
    if stdout_path and os.path.isfile(stdout_path):
        with open(stdout_path, "rb") as handle:
            slim["trace"] = trace.summarize_claude_stream(handle.read())
    report = usage_report.usage_report([{"seq": 1, "type": "host_call", "data": slim}])
    known = report["totals"]["knownTokens"] if not report["totals"]["unknownUsageCalls"] else None
    budget_ledger.record(args.ledger, args.label, known)
    text = ((result.get("structuredResult") or {}).get("text")) or ""
    with open(os.path.join(out, "review.txt"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    verdicts = VERDICT_RE.findall(text)
    summary = {"executionStatus": result["executionStatus"], "failureReasons": result["failureReasons"], "policyViolations": result["policyViolations"],
               "changedPaths": result.get("changedPaths"), "verdict": verdicts[-1] if verdicts else "UNABLE_TO_REVIEW", "totals": report["totals"], "gate": gate,
               "usageSamples": adapter.samples, "model": report["calls"][0].get("model"), "turns": report["calls"][0].get("turns"), "trace": slim.get("trace")}
    with open(os.path.join(out, "review-result.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(summary, indent=2, default=str) + "\n")
    print(json.dumps({k: summary[k] for k in ("executionStatus", "failureReasons", "policyViolations", "verdict", "totals")}, indent=2, default=str))
    return 0 if result["executionStatus"] == hc.SUCCEEDED and verdicts else 1


if __name__ == "__main__":
    sys.exit(main())
