#!/usr/bin/env python3
"""AH-14: builds the Cogic profile 0.4.0-q3b (repository copy, DRAFT) and, for a run, the approved copy and the workflow spec outside the project. Calls no AI.

Usage: python make_profile_and_spec.py --repo-profile            writes profiles/cogic/profile.v0.4.0-q3b.json
       python make_profile_and_spec.py --run CLONE RUNDIR        writes RUNDIR/trusted/profile.json (APPROVED copy) and RUNDIR/spec.json for the agent clone CLONE
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import task  # noqa: E402
from agent_harness import jsonutil, profile as prof  # noqa: E402

BUILD = "C:/dev/harness-runs/ah14-q3/build"


def repo_profile():
    src = json.load(open(os.path.join(ROOT, "profiles", "cogic", "profile.v0.3.1-q3.json"), encoding="utf-8"))
    p = json.loads(json.dumps(src))
    p["version"] = "0.4.0-q3b"
    p["status"] = "DRAFT"
    p["description"] = src["description"] + (
        " v0.4.0-q3b (AH-14): for Q3 unit 2b. Adds build-all (the full build, required) and brings host-tests back as an OPTIONAL heavy check: it is listed but not required, so "
        "the controller asks for an approval and records NOT_RUN when it is denied (harness PR #25) instead of failing the run."
    )
    c = p["commands"]
    c["notes"] = c["notes"] + (
        " v0.4.0: build-all is `npm run build:all` (webview build, copy to media/webview, compile); it checks that the webview code compiles, which the root tsc does not. "
        "host-tests is `npm test`, the real VS Code suite; it needs build-all first (the verify list is run in order) and an approval."
    )
    verify = [v for v in c["verify"] if v["id"] != "host-tests"]
    verify.append({"id": "build-all", "argv": ["npm", "run", "-s", "build:all"], "produces": "check", "parser": "exit-code", "timeoutSeconds": 600})
    verify.append({"id": "host-tests", "argv": ["npm", "test"], "produces": "test-results", "parser": "mocha", "timeoutSeconds": 900, "heavy": True})
    c["verify"] = verify
    for v in verify:
        if v["id"] == "compile-q3":
            v["argv"][-1] = BUILD
        if v["id"] == "unit-tests":
            v["argv"][-1] = BUILD + "/test/jsxProps*.test.js"
    required = ["lint", "lint-webview", "typecheck", "compile-q3", "unit-tests", "build-all"]
    p["evidence"]["requiredChecks"] = required
    p["evidence"]["policy"]["requiredChecks"] = required
    p["roles"]["implementer"]["write"] = list(task.SCOPE)
    return p


def write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def main():
    if sys.argv[1] == "--repo-profile":
        out = os.path.join(ROOT, "profiles", "cogic", "profile.v0.4.0-q3b.json")
        write(out, repo_profile())
        print("written", out)
        return 0
    clone, rundir = os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
    p = repo_profile()
    p["status"] = "APPROVED"
    p["description"] += " APPROVED copy for the AH-14 Q3 U2b run only (owner message: 2 implementation calls, 1 review, 250000 known tokens, 900 s, subscription auth, host tests and Playwright checks within the resource guard)."
    trusted = os.path.join(rundir, "trusted", "profile.json")
    write(trusted, p)
    with open(trusted, "rb") as handle:
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read())))
    head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    spec = {
        "schemaVersion": "ah.workflow.v1", "taskId": task.TASK_ID, "runId": "ah14-q3u2b-run-1", "projectId": "cogic", "projectRoot": clone,
        "commit": {"sha": head, "check": "git"}, "host": "claude", "hosts": {"implementer": "claude", "reviewer": "claude"},
        "steps": {"plan": {"enabled": False}, "implement": {"prompt": task.TASK_TEXT, "writeScope": list(task.SCOPE)}, "review": {"mode": "always"}},
        "checks": {"profile": trusted, "profileDigest": digest, "outputRoot": os.path.join(rundir, "evidence")},
        "context": {"files": task.CONTEXT_FILES, "maxBytes": task.CONTEXT_MAX_BYTES, "maxFileBytes": task.CONTEXT_MAX_FILE_BYTES, "retry": "excerpts"},
        "claudeStream": True,
        "budget": {"maxAgentCalls": task.MAX_AGENT_CALLS, "maxRetries": 1, "maxWallSeconds": task.GROUP_SECONDS, "maxTokens": task.TOKEN_CAP_KNOWN,
                   "onUnknownUsage": "block", "enforceStreamInput": True},
        "hostTimeoutSeconds": 420,
    }
    write(os.path.join(rundir, "spec.json"), spec)
    print(json.dumps({"profileDigest": digest, "commit": head}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
