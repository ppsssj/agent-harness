#!/usr/bin/env python3
"""Trusted pilot profile for Peephole P3B-1 (conditions B and C): the four repository checks only, taken from profiles/peephole/profile.json. Calls no AI.

Usage: make_profile.py OUT_PROFILE_JSON     (OUT must lie outside the project). Prints the profile digest.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, os.path.join(ROOT, "tests", "python"))
from agent_harness import jsonutil, profile as prof  # noqa: E402
from test_runner import make_profile  # noqa: E402

SCOPE = ["services/preview-worker/workerMetrics.ts", "tests/previewWorkerMetrics*.test.ts"]
IDS = ("format", "lint", "typecheck", "unit-tests")


def build():
    with open(os.path.join(ROOT, "profiles", "peephole", "profile.json"), encoding="utf-8") as handle:
        source = json.load(handle)
    commands = [c for c in source["commands"]["verify"] if c["id"] in IDS]
    assert [c["id"] for c in commands] == list(IDS)
    p = make_profile(commands, required_checks=IDS, allowed=("npm", "node"))
    p["profileId"], p["version"] = "peephole-p3b1-pilot", "ah18-1"
    p["roles"]["implementer"]["write"] = SCOPE
    p["roles"]["implementer"]["tools"] = ["read", "search", "edit", "write"]
    p["protected"] = {"globs": ["package.json", "package-lock.json", "services/preview-worker/workerLog.ts"]}
    return p


def main():
    out = os.path.abspath(sys.argv[1])
    with open(out, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(build(), handle, indent=1)
    with open(out, "rb") as handle:
        print(prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read()))))


if __name__ == "__main__":
    main()
