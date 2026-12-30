#!/usr/bin/env python3
"""AH-15: profile 0.4.1-q3b-scene (write scope: scene.ts only; the checks of 0.4.0-q3b unchanged) and the workflow spec of the second U2b call. Calls no AI.

Usage: make_profile_and_spec.py --repo-profile | --run CLONE RUNDIR
"""
import importlib.util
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

spec_ah14 = importlib.util.spec_from_file_location("ah14_make", os.path.join(ROOT, "examples", "ah14", "q3u2b", "make_profile_and_spec.py"))
ah14 = importlib.util.module_from_spec(spec_ah14)
sys.modules["task"] = task  # the AH-14 module imports `task` too; it only needs the scope names it uses, which it reads from its own directory below
spec_ah14.loader.exec_module(ah14)


def repo_profile():
    p = ah14.repo_profile()
    p["version"] = "0.4.1-q3b-scene"
    p["description"] += " v0.4.1 (AH-15): the second U2b call may write webview-ui/src/webgl/scene.ts only; checks, required set and the optional heavy host-tests are those of 0.4.0-q3b."
    p["roles"]["implementer"]["write"] = list(task.SCOPE)
    return p


def main():
    if sys.argv[1] == "--repo-profile":
        out = os.path.join(ROOT, "profiles", "cogic", "profile.v0.4.1-q3b-scene.json")
        ah14.write(out, repo_profile())
        print("written", out)
        return 0
    clone, rundir = os.path.abspath(sys.argv[2]), os.path.abspath(sys.argv[3])
    p = repo_profile()
    p["status"] = "APPROVED"
    p["description"] += " APPROVED copy for the AH-15 U2b scene.ts call only (owner message: 1 implementation call, at most 1 review, no automatic retry, 250000 known tokens in total, 900 s, subscription auth)."
    trusted = os.path.join(rundir, "trusted", "profile.json")
    ah14.write(trusted, p)
    with open(trusted, "rb") as handle:
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read())))
    head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    spec = {
        "schemaVersion": "ah.workflow.v1", "taskId": task.TASK_ID, "runId": "ah15-q3u2b-scene-run-1", "projectId": "cogic", "projectRoot": clone,
        "commit": {"sha": head, "check": "git"}, "host": "claude", "hosts": {"implementer": "claude", "reviewer": "claude"},
        "steps": {"plan": {"enabled": False}, "implement": {"prompt": task.TASK_TEXT, "writeScope": list(task.SCOPE)}, "review": {"mode": "always"}},
        "checks": {"profile": trusted, "profileDigest": digest, "outputRoot": os.path.join(rundir, "evidence")},
        "context": {"files": task.CONTEXT_FILES, "maxBytes": task.CONTEXT_MAX_BYTES, "maxFileBytes": task.CONTEXT_MAX_FILE_BYTES, "retry": "excerpts"},
        "claudeStream": True,
        "budget": {"maxAgentCalls": task.MAX_AGENT_CALLS, "maxRetries": 0, "maxWallSeconds": task.GROUP_SECONDS, "maxTokens": task.TOKEN_CAP_KNOWN,
                   "onUnknownUsage": "block", "enforceStreamInput": True},
        "hostTimeoutSeconds": 420,
    }
    ah14.write(os.path.join(rundir, "spec.json"), spec)
    print(json.dumps({"profileDigest": digest, "commit": head}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
