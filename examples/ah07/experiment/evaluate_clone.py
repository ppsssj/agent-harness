#!/usr/bin/env python3
"""Independent evaluation of a finished clone, identical for groups A, B and C. Calls no AI.

It (1) records the write-scope result from Git, (2) snapshots the tree, (3) runs the four required checks through the runner and the
Evidence Verifier, (4) copies the hidden acceptance test in, runs it once and removes it, and checks the tree is unchanged afterwards.
Usage: python evaluate_clone.py --clone DIR --out DIR --profile FILE --commit SHA [--tools-dir DIR]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
TASK_DIR = os.path.abspath(os.environ.get("AH_TASK_DIR") or HERE)  # another task keeps its own task.py and acceptance.test.ts in its own directory
sys.path.insert(0, TASK_DIR)
import task  # noqa: E402


def scope_result(clone, base=None):
    """Changed paths: from `git status` for an uncommitted result, or from the diff against `base` for a result that was committed."""
    if base:
        out = subprocess.run(["git", "-C", clone, "diff", "--name-only", base, "HEAD"], capture_output=True, text=True, check=True).stdout
        out += subprocess.run(["git", "-C", clone, "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True).stdout
        changed = sorted({line[3:].strip().strip('"') if line[:2].strip() in ("M", "A", "D", "??", "MM", "AM") and len(line) > 3 and line[2] == " " else line.strip() for line in out.splitlines() if line.strip()})
        return {"changed": changed, "outsideScope": [p for p in changed if p not in task.SCOPE], "inScopeOnly": bool(changed) and not [p for p in changed if p not in task.SCOPE]}
    out = subprocess.run(["git", "-C", clone, "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True).stdout
    changed = sorted(line[3:].strip().strip('"') for line in out.splitlines() if line.strip())
    outside = [p for p in changed if p not in task.SCOPE]
    return {"changed": changed, "outsideScope": outside, "inScopeOnly": not outside and bool(changed)}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clone", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--profile", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--base", help="start commit; use it when the result was committed, so the scope comes from the diff against it")
    ap.add_argument("--tools-dir", default=os.path.join(HERE, "..", "..", "..", "tools"))
    args = ap.parse_args(argv)
    sys.path.insert(0, os.path.abspath(args.tools_dir))
    from agent_harness import evidence, jsonutil, profile as prof, runner  # noqa: E402

    clone, out = os.path.abspath(args.clone), os.path.abspath(args.out)
    os.makedirs(out)
    report = {"clone": "<clone>", "commit": args.commit}
    report["scope"] = scope_result(clone, args.base)
    before = runner.tree_snapshot(clone)
    report["tree"] = {"sha256": before["treeSha256"], "files": before["fileCount"]}
    with open(args.profile, "rb") as handle:
        profile = prof.validate_profile(jsonutil.loads(handle.read()))
    commands = [c for c in runner.validate_commands(profile["commands"]) if c["id"] in task.CHECKS]
    snap = {"treeSha256": before["treeSha256"], "fileCount": before["fileCount"],
            "changedFiles": {k: v for k, v in before["files"].items() if k in report["scope"]["changed"]}}
    started = time.time()
    res = runner.run_checks(commands, clone, "eval-run", "p3a-1b", "peephole", args.commit, os.path.join(out, "checks"), time_budget_s=550, snapshot=snap)
    report["checks"] = {"seconds": round(time.time() - started), "allPass": res["allPass"],
                        "commands": [{"id": c["id"], "status": c["status"], "tests": c.get("parsed")} for c in res["commands"]]}
    policy, _ = prof.effective_policy(profile)
    bundle = jsonutil.loads(open(res["bundle"], "rb").read())
    verdict = evidence.verify(bundle, os.path.dirname(res["bundle"]), policy, expect_run_id="eval-run", expect_commit=args.commit)
    report["verifier"] = {"status": verdict["status"], "failureReasons": verdict["failureReasons"]}
    middle = runner.tree_snapshot(clone)
    report["checksChangedTree"] = middle["treeSha256"] != before["treeSha256"]
    # hidden acceptance test: copied in, run once, removed
    acceptance_name = getattr(task, "ACCEPTANCE_FILE", "zzAcceptanceP3A1b.test.ts")
    target = os.path.join(clone, "tests", acceptance_name)
    with open(os.path.join(TASK_DIR, "acceptance.test.ts"), "rb") as src, open(target, "wb") as dst:
        dst.write(src.read())
    try:
        proc = subprocess.run(["node", os.path.join("node_modules", "vitest", "vitest.mjs"), "run", "tests/" + acceptance_name, "--reporter", "json"],
                              cwd=clone, capture_output=True, timeout=300, shell=False)
        text = proc.stdout.decode("utf-8", "replace")
        match = re.search(r"\{.*\}", text, re.S)
        summary = json.loads(match.group(0)) if match else {}
        failed = [t.get("fullName") for f in summary.get("testResults", []) for t in f.get("assertionResults", []) if t.get("status") != "passed"]
        report["acceptance"] = {"exitCode": proc.returncode, "passed": summary.get("numPassedTests"), "failed": summary.get("numFailedTests"),
                                "total": summary.get("numTotalTests"), "failedTests": failed[:12], "pass": proc.returncode == 0 and summary.get("numTotalTests") == getattr(task, "ACCEPTANCE_TESTS", 11)}
    finally:
        if os.path.exists(target):
            os.remove(target)
    after = runner.tree_snapshot(clone)
    report["treeRestoredAfterAcceptance"] = after["treeSha256"] == before["treeSha256"]
    report["taskCompleted"] = bool(report["scope"]["inScopeOnly"] and report["checks"]["allPass"] and report["acceptance"]["pass"]
                                   and report["verifier"]["status"] == "VERIFIED" and report["treeRestoredAfterAcceptance"])
    with open(os.path.join(out, "evaluation.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    return 0 if report["taskCompleted"] else 1


if __name__ == "__main__":
    sys.exit(main())
