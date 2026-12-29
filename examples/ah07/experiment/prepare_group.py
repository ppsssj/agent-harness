#!/usr/bin/env python3
"""Prepare the trusted files for experiment group B (earlier harness) or C (optimized harness). No AI is called.

The harness code is chosen with --tools-dir (the `tools` directory of a checkout at the pinned commit), so B really runs the
older code. Everything that defines the task is shared (task.py): same text, same write scope, same four checks, same limits.

Usage: python prepare_group.py --group B|C --clone DIR --base DIR --tools-dir DIR --profile-source FILE --commit SHA
"""
import argparse
import copy
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TASK_DIR = os.path.abspath(os.environ.get("AH_TASK_DIR") or HERE)  # another task keeps its own task.py in its own directory
sys.path.insert(0, TASK_DIR)
import task  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--group", choices=("B", "C"), required=True)
    ap.add_argument("--clone", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--tools-dir", required=True)
    ap.add_argument("--profile-source", required=True, help="the DRAFT Peephole profile of the harness version being used")
    ap.add_argument("--commit", required=True)
    ap.add_argument("--max-tokens", type=int, default=150000)
    ap.add_argument("--run-label", help="suffix of the run id and profile id when two harness versions use the same group settings (default: the group letter)")
    args = ap.parse_args(argv)
    sys.path.insert(0, os.path.abspath(args.tools_dir))
    from agent_harness import jsonutil, profile as prof  # noqa: E402

    clone, base = os.path.abspath(args.clone), os.path.abspath(args.base)
    if os.path.commonpath([clone, base]) == clone:
        raise SystemExit("--base must be outside the clone")
    head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", clone, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip()
    if head != args.commit or dirty:
        raise SystemExit("the clone must be clean and at the pinned commit")
    with open(args.profile_source, "rb") as handle:
        p = copy.deepcopy(json.loads(handle.read().decode("utf-8")))
    p["profileId"] = "peephole-eval-" + (args.run_label or args.group).lower()
    p["status"] = "APPROVED"
    p["description"] = ("Evaluation profile for the AH-07C comparison only (group %s); approved for this evaluation by the requester in chat. "
                        "Requires the four checks that run on a Windows controller; not the repository profile." % args.group)
    checks = list(task.CHECKS)
    p["evidence"] = {"requiredKinds": ["test-results"], "requiredChecks": checks,
                     "policy": {"schemaVersion": "ah.policy.v1", "requiredClaims": ["outcome", "tests"], "requiredEvidenceKinds": ["test-results"],
                                "requiredChecks": checks, "passRequiresEvidenceKinds": ["test-results"], "passRequiresMinPassedTests": 1,
                                "requireExpectedIdentity": True}}
    p["roles"]["implementer"]["write"] = list(task.SCOPE)
    p["commands"]["verify"] = [c for c in p["commands"]["verify"] if c["id"] in checks]
    if args.group == "C":  # a deterministic formatter is one of the optimizations under test
        p["commands"]["fix"] = [{"id": "prettier-fix", "argv": ["npm", "exec", "--", "prettier", "--write", "--ignore-unknown", "{files}"], "timeoutSeconds": 120}]
    os.makedirs(base)
    profile_path = os.path.join(base, "trusted", "profile.json")
    os.makedirs(os.path.dirname(profile_path))
    with open(profile_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(p, indent=2) + "\n")
    with open(profile_path, "rb") as handle:
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read())))
    evidence_out, state = os.path.join(base, "evidence"), os.path.join(base, "state")
    os.makedirs(evidence_out)
    os.makedirs(state)
    review = ({"mode": "always"} if args.group == "B"
              else {"mode": "risk", "requireGlobs": ["services/preview-worker/*"], "testGlobs": ["tests/*.test.ts"]})
    spec = {
        "schemaVersion": "ah.workflow.v1", "taskId": getattr(task, "TASK_ID", "p3a-1b-wiring"), "runId": "%s-%s-run-1" % (getattr(task, "RUN_PREFIX", "p3a-1b"), (args.run_label or args.group).lower()), "projectId": "peephole",
        "projectRoot": clone, "commit": {"sha": args.commit, "check": "git"}, "host": "claude", "hosts": {"implementer": "claude", "reviewer": "claude"},
        "steps": {"plan": {"enabled": False}, "implement": {"prompt": task.TASK_TEXT, "writeScope": list(task.SCOPE)}, "review": review},
        "checks": {"profile": profile_path, "profileDigest": digest, "outputRoot": evidence_out},
        "budget": {"maxAgentCalls": getattr(task, "MAX_AGENT_CALLS", 4), "maxRetries": 1, "maxWallSeconds": 600, "maxTokens": args.max_tokens, "maxCost": "0.50", "costCurrency": "USD",
                   "costSource": "hostReportedEstimate", "onUnknownUsage": "block"},
        "hostTimeoutSeconds": 300,
    }
    if args.group == "C":
        spec["claudeStream"] = True
        spec["context"] = {"files": list(task.CONTEXT_FILES), "maxBytes": 40000, "maxFileBytes": 16000}
        spec["budget"].update(maxPromptBytes=60000, maxOutputTokens=40000, maxUncachedInputTokens=60000, stepMaxTokens={"implement": 100000, "review": 60000})
    spec_path = os.path.join(base, "spec.json")
    with open(spec_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(spec, indent=2) + "\n")
    print(json.dumps({"base": base, "spec": spec_path, "profile": profile_path, "profileDigest": digest, "state": state, "evidence": evidence_out,
                      "commit": args.commit, "group": args.group}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
