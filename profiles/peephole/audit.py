#!/usr/bin/env python3
"""Import a Peephole evidence group and verify it with the profile's policy in one step (AUDIT of past evidence).

Usage: python profiles/peephole/audit.py --evidence-root DIR --group P2B --out NEWDIR [--git-repo wsl:<distro>:<path>]
Nothing under the evidence root is written. Exit code: the verifier's (0 only for VERIFIED).
"""
import argparse
import collections
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("AH_TOOLS_DIR") or os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, HERE)

import importer  # noqa: E402
from agent_harness import evidence, jsonutil, profile as prof  # noqa: E402


def audit(evidence_root, group, out, git_repo=None, commit=None, baseline_commit=None, profile_path=None):
    profile_path = profile_path or os.path.join(HERE, "profile.json")
    with open(profile_path, "rb") as handle:
        profile = prof.validate_profile(jsonutil.loads(handle.read()))
    policy, digest = prof.effective_policy(profile)
    report = importer.build(argparse.Namespace(evidence_root=evidence_root, group=group, out=out, git_repo=git_repo, commit=commit,
                                                baseline_commit=baseline_commit, min_samples=int(policy["minSamples"])))
    with open(os.path.join(out, "bundle.json"), "rb") as handle:
        bundle = jsonutil.loads(handle.read())
    evidence.validate_bundle(bundle)
    result = evidence.verify(bundle, out, policy, expect_run_id=bundle["runId"], expect_commit=bundle["commitSha"])
    with open(os.path.join(out, "verification-result.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(result, indent=2, sort_keys=True) + "\n")
    return report, result, digest


def summarize(report, result, digest):
    by_type = collections.Counter()
    for check in result["checks"]:
        if check["id"].startswith("claim.") and check["status"] == "PASS":
            by_type[check["id"].split(".")[2]] += 1
    lines = ["%s: %s (exit %d), policy digest %s" % (report["group"], result["status"], result["exitCode"], digest[:12]),
             "  commit audited: %s" % report["subjectCommit"],
             "  verified claims: %s" % dict(by_type),
             "  not passing: %s" % ", ".join(sorted(result["failureReasons"])),
             "  importer findings: %s" % ", ".join(sorted({f["code"] for f in report["findings"]})),
             "  claims the importer could not verify: %d" % len(report["unsupported"])]
    return "\n".join(lines)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence-root", required=True)
    p.add_argument("--group", required=True, choices=sorted(importer.GROUPS))
    p.add_argument("--out", required=True)
    p.add_argument("--git-repo")
    p.add_argument("--commit")
    p.add_argument("--baseline-commit")
    args = p.parse_args(argv)
    report, result, digest = audit(args.evidence_root, args.group, args.out, args.git_repo, args.commit, args.baseline_commit)
    print(summarize(report, result, digest))
    return result["exitCode"]


if __name__ == "__main__":
    sys.exit(main())
