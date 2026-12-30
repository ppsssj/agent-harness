#!/usr/bin/env python3
"""AH-18 step 0: build the scratch project, trusted profile and workflow spec for the one real stream-guard check. Calls no AI.

Usage: guard_check_setup.py ROOT [PER_CALL_CAP TOTAL_CAP]   (default 40000 80000; ROOT must not exist and must lie outside every product and evidence folder)
"""
import hashlib
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tests", "python"))
from agent_harness import jsonutil, profile as prof  # noqa: E402
from test_runner import UNIT, make_profile  # noqa: E402

PROMPT = ("This is a read-only exercise. Read these three files, strictly one file per tool call, and wait for each result before the next call: "
          "docs/a.txt, docs/b.txt, docs/c.txt. Then answer with the number of lines of each file in one sentence. "
          "Do not create, edit or delete any file. Do not search. Do not read anything else.")


def main():
    root = os.path.abspath(sys.argv[1])
    per_call, total = (int(sys.argv[2]), int(sys.argv[3])) if len(sys.argv) > 3 else (40000, 80000)
    if os.path.exists(root):
        sys.exit("ROOT exists")
    proj, trusted, state = (os.path.join(root, n) for n in ("proj", "trusted", "state"))
    for d in (os.path.join(proj, "docs"), os.path.join(proj, "tests"), os.path.join(proj, "scratch-out"), trusted, state):
        os.makedirs(d)
    for name in "abc":
        with open(os.path.join(proj, "docs", name + ".txt"), "w", newline="\n") as handle:
            handle.write("".join("%s line %d: plain public text for the stream guard check\n" % (name, i) for i in range(1, 8 + "abc".index(name))))
    with open(os.path.join(proj, "tests", "test_ok.py"), "w", newline="\n") as handle:
        handle.write("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_ok(self):\n        self.assertTrue(True)\n")
    with open(os.path.join(proj, "tests", "__init__.py"), "w") as handle:  # AH-18 second check: the first scratch project lacked it, so its unit-tests command failed
        handle.write("")
    with open(os.path.join(proj, "scratch-out", ".keep"), "w") as handle:
        handle.write("")
    for cmd in (["init", "-q"], ["add", "."], ["-c", "user.email=g@g", "-c", "user.name=g", "commit", "-qm", "scratch"]):
        subprocess.run(["git", "-C", proj] + cmd, check=True, capture_output=True)
    sha = subprocess.run(["git", "-C", proj, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    p = make_profile([UNIT])
    p["roles"]["implementer"]["write"] = ["scratch-out/**"]
    path = os.path.join(trusted, "profile.json")
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(p, handle, indent=1)
    with open(path, "rb") as handle:
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read())))
    spec = {"schemaVersion": "ah.workflow.v1", "taskId": "ah18-guard", "runId": "ah18-guard-" + os.path.basename(root)[-1], "projectId": "fixture", "projectRoot": proj,
            "commit": {"sha": sha, "check": "git"}, "host": "claude", "hosts": {"implementer": "claude"},
            "steps": {"plan": {"enabled": False}, "implement": {"prompt": PROMPT, "writeScope": ["scratch-out/**"]}, "review": {"mode": "never"}},
            "checks": {"profile": path, "profileDigest": digest, "outputRoot": os.path.join(root, "evidence")}, "claudeStream": True,
            "budget": {"maxAgentCalls": 1, "maxRetries": 0, "maxWallSeconds": 120, "maxTokens": total, "onUnknownUsage": "block", "enforceStreamInput": True,
                       "v2": True, "streamStopMode": "predicted", "perCallMaxTokens": per_call},
            "hostTimeoutSeconds": 75}
    with open(os.path.join(root, "spec.json"), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(spec, handle, indent=1)
    print(json.dumps({"root": root, "commit": sha, "profileDigest": digest}))


if __name__ == "__main__":
    main()
