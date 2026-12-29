#!/usr/bin/env python3
"""One arm of the AH-10 controlled retry pilot: the retry call of an implementer that has just failed a check, from a pre-written failing commit.

R1 gets the whole context pack again (the controller's context.retry "full"); R2 gets the AH-08 excerpt pack (context.retry "excerpts"). Everything
else is identical: task text, failure feedback built by the controller's own function, tools, write scope, model, limits. At most ONE real call.

Usage: AH_ALLOW_REAL_HOST_EXECUTION=1 python run_pilot.py --arm R1|R2 --clone DIR --profile FILE --commit SHA --out DIR --ledger FILE [--dry]
--dry builds and prints everything except the call. Exit codes: 0 call made, 3 not allowed to call (no check failed, budget, incomplete input), 1 call failed.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "ah09")))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..", "tools")))
import budget_ledger  # noqa: E402
import task  # noqa: E402
from sampling import SamplingAdapter  # noqa: E402
from agent_harness import contextpack, jsonutil, profile as prof, roles, runner, trace  # noqa: E402
from agent_harness.hosts import contract as hc, process  # noqa: E402
from agent_harness.workflow import controller as ctl, usage_report  # noqa: E402

CONTEXT_MAX_BYTES, CONTEXT_MAX_FILE_BYTES, EXCERPT_LINES = 40000, 16000, 20  # the workflow spec defaults used by every earlier experiment


def git(clone, *args):
    return subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True, check=True).stdout.strip()


class _Events:
    """The one thing Controller.retry_feedback_text reads from its object: the previous attempt's changed paths."""

    def __init__(self, changed):
        self.events = [{"seq": 1, "type": "host_call", "data": {"role": "implementer", "changedPaths": changed}}]


def feedback_text(failures, changed):
    return ctl._Run.retry_feedback_text(_Events(changed), failures)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--arm", required=True, choices=["R1", "R2"])
    ap.add_argument("--clone", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--step-token-cap", type=int, default=50000)
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--feedback-file", help="reuse this failure feedback text (written by the first arm) so both arms get byte-identical feedback")
    args = ap.parse_args(argv)
    clone, out = os.path.abspath(args.clone), os.path.abspath(args.out)
    if git(clone, "rev-parse", "HEAD") != args.commit or git(clone, "status", "--porcelain"):
        raise SystemExit("the clone must be clean and at the failing commit")
    os.makedirs(out)

    # 1. the failure, produced by ordinary programs through the runner (no model)
    with open(args.profile, "rb") as handle:
        profile = prof.validate_profile(jsonutil.loads(handle.read()))
    commands = [c for c in runner.validate_commands(profile["commands"]) if c["id"] in task.CHECKS]
    before = runner.tree_snapshot(clone)
    checks = runner.run_checks(commands, clone, "ah10-%s-failing-state" % args.arm.lower(), task.TASK_ID, "peephole", args.commit, os.path.join(out, "failing-state-checks"),
                               time_budget_s=300, snapshot={"treeSha256": before["treeSha256"], "fileCount": before["fileCount"], "changedFiles": {}})
    evidence_dir = os.path.join(os.path.dirname(checks["bundle"]), "evidence")
    failures = [runner.summarize_failure(r, evidence_dir) for r in checks["commands"] if r["status"] != "PASS"]
    after = runner.tree_snapshot(clone)
    gate = {"allPass": checks["allPass"], "failedChecks": [f["id"] for f in failures], "treeBefore": before["treeSha256"], "treeAfter": after["treeSha256"],
            "locations": [[loc[0], loc[1]] for f in failures for loc in (f.get("locations") or [])]}
    if checks["allPass"] or not failures or before["treeSha256"] != after["treeSha256"]:
        print(json.dumps({"state": "BLOCKED", "reasons": ["NO_STABLE_FAILURE_TO_RETRY"], "gate": gate}, indent=2))
        return 3

    # 2. the prompt, built from the controller's own pieces
    changed = list(task.SCOPE)  # the files the previous (pre-written) attempt changed: the write scope
    prompt = task.TASK_TEXT
    mode, fallback = "full", None
    pack_files = list(task.CONTEXT_FILES)
    if args.arm == "R2":
        locations = [(path, line, msg) for item in failures for (path, line, msg) in item.get("locations") or []]
        if not locations:
            fallback = "NO_LOCATION_PRINTED"
        else:
            text, manifest = contextpack.excerpt_pack(clone, locations, changed, EXCERPT_LINES, CONTEXT_MAX_BYTES, also_readable=pack_files)
            if manifest["complete"] and text:
                mode = "excerpts"
            else:
                fallback = "EXCERPT_INCOMPLETE:" + ",".join(sorted({u["reason"] for u in manifest["unmapped"]}))
    if mode == "full":
        pack_files += [p for p in changed if p not in pack_files]
        text, manifest = contextpack.build_pack(clone, pack_files, CONTEXT_MAX_BYTES, CONTEXT_MAX_FILE_BYTES, volatile=task.SCOPE)
    prompt += "\n\n" + text
    prompt += "\n\nThe previous attempt was rejected. Codes: REQUIRED_CHECK_FAILED"
    fb = open(args.feedback_file, encoding="utf-8").read() if args.feedback_file else feedback_text(failures, changed)
    prompt += fb
    info = {"arm": args.arm, "contextMode": mode, "fallback": fallback, "packBytes": manifest.get("bytes"), "packSha256": manifest.get("sha256"),
            "promptBytes": len(prompt.encode("utf-8")), "promptSha256": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
            "feedbackSha256": hashlib.sha256(fb.encode("utf-8")).hexdigest(), "gate": gate,
            "files": [{k: e.get(k) for k in ("path", "ranges", "included", "bytes")} for e in manifest["files"]]}
    with open(os.path.join(out, "feedback.txt"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(fb)
    with open(os.path.join(out, "prompt.txt"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(prompt)
    with open(os.path.join(out, "prompt-info.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(info, indent=2) + "\n")
    if args.dry:
        print(json.dumps({k: v for k, v in info.items() if k != "files"}, indent=2))
        return 0
    if fallback:
        print(json.dumps({"state": "BLOCKED", "reasons": ["R2_FELL_BACK_TO_FULL:" + fallback], "info": info}, indent=2))
        return 3

    # 3. the one real call
    if os.environ.get("AH_ALLOW_REAL_HOST_EXECUTION") != "1":
        raise SystemExit("set AH_ALLOW_REAL_HOST_EXECUTION=1 to allow the one real call")
    ok, why = budget_ledger.may_start(args.ledger, need_tokens=20000)
    if not ok:
        print(json.dumps({"state": "BLOCKED", "reasons": [why]}))
        return 3
    env, forbidden = process.build_child_env()
    if forbidden:
        raise SystemExit("credential environment variables are present; refusing")
    adapter = SamplingAdapter()
    cap = min(args.step_token_cap, budget_ledger.remaining(args.ledger)["tokens"])
    policy = roles.policy_for("implementer", write_scope=tuple(task.SCOPE), approval_id="approval-ah10-pilot-owner-chat", max_input_tokens=cap)
    request = hc.HostRequest(task_id="ah10-" + args.arm.lower(), run_id="ah10-%s-1" % args.arm.lower(), project_root=clone, role="implementer", prompt=prompt,
                             timeout_s=float(args.timeout), policy=policy, log_root=os.path.join(out, "host-logs"))
    result = adapter.run(request)
    slim = {k: result.get(k) for k in ("executionStatus", "exitCode", "failureReasons", "policyViolations", "changedPaths", "telemetry", "telemetryStatus", "resultPath", "timedOut",
                                       "cancelled", "unsupported", "partialUsage", "sessionId")}
    slim.update(role="implementer", step="implement", durationMs=(result.get("durationMs") or {}).get("value"), promptBytes=len(prompt.encode("utf-8")), host=adapter.name)
    stdout_path = result.get("stdoutPath")
    if stdout_path and os.path.isfile(stdout_path):
        with open(stdout_path, "rb") as handle:
            slim["trace"] = trace.summarize_claude_stream(handle.read())
    report = usage_report.usage_report([{"seq": 1, "type": "host_call", "data": slim}])
    known = report["totals"]["knownTokens"] if not report["totals"]["unknownUsageCalls"] else None
    budget_ledger.record(args.ledger, "ah10-pilot-" + args.arm, known)
    summary = {"arm": args.arm, "executionStatus": result["executionStatus"], "failureReasons": result["failureReasons"], "policyViolations": result["policyViolations"],
               "changedPaths": result.get("changedPaths"), "totals": report["totals"], "call": report["calls"][0], "usageSamples": adapter.samples, "info": info,
               "replyText": ((result.get("structuredResult") or {}).get("text")) or ""}
    with open(os.path.join(out, "pilot-result.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(summary, indent=2, default=str) + "\n")
    print(json.dumps({k: summary[k] for k in ("arm", "executionStatus", "failureReasons", "policyViolations", "changedPaths", "totals")}, indent=2, default=str))
    return 0 if result["executionStatus"] == hc.SUCCEEDED else 1


if __name__ == "__main__":
    sys.exit(main())
