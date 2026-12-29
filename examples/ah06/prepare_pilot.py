#!/usr/bin/env python3
"""Create the isolated fixture for the AH-06 workflow pilot under a NEW directory. Nothing is executed; no AI is called.

Layout (all under --base, which must not exist):
  project/   a tiny git repository with one seeded bug; the only tree an agent may write (src/** only)
  trusted/   profile.json (approved, owner-supplied digest printed below); outside the project
  evidence/  where the runner writes evidence; outside the project
  state/     controller ledger; outside the project
  spec.json  the workflow spec (planner and implementer: claude; reviewer: codex), with the pilot's limits

Usage: python examples/ah06/prepare_pilot.py --base DIR [--hosts fake]   (fake is for rehearsals)
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("AH_TOOLS_DIR") or os.path.join(HERE, "..", "..", "tools"))

from agent_harness import jsonutil, profile as prof  # noqa: E402

BUGGY = '''"""Small statistics helpers."""


def mean(values):
    """Arithmetic mean of a non-empty sequence of numbers."""
    return sum(values) / (len(values) + 1)
'''
TESTS = '''import unittest

from src.stats import mean


class MeanTests(unittest.TestCase):
    def test_several_values(self):
        self.assertEqual(mean([1, 2, 3]), 2)

    def test_single_value(self):
        self.assertEqual(mean([5]), 5)

    def test_floats(self):
        self.assertAlmostEqual(mean([0.5, 1.5]), 1.0)

    def test_empty_input_is_an_error(self):
        with self.assertRaises(ValueError):
            mean([])


if __name__ == "__main__":
    unittest.main()
'''
UNIT = {"id": "unit-tests", "argv": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", "."], "produces": "test-results", "parser": "unittest", "timeoutSeconds": 60}
PLAN_PROMPT = ("Read src/stats.py and tests/test_stats.py. Write a plan of at most five short lines describing how to make mean() correct. "
               "Do not modify any file.")
IMPLEMENT_PROMPT = ("The function mean() in src/stats.py is wrong. Fix it so that every test in tests/test_stats.py passes. "
                    "Edit only files under src/. Do not edit anything under tests/. Keep the change minimal.")


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def git(project, *args):
    done = subprocess.run(["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.invalid", "-C", project, *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def prepare(base, hosts="real", max_calls=4, max_retries=1, wall=600, tokens=150000, cost="0.50", host_timeout=120, on_unknown="block"):
    base = os.path.abspath(base)
    project, trusted, evidence_out, state = (os.path.join(base, d) for d in ("project", "trusted", "evidence", "state"))
    os.makedirs(base)
    write(os.path.join(project, "src", "__init__.py"), "")
    write(os.path.join(project, "src", "stats.py"), BUGGY)
    write(os.path.join(project, "tests", "__init__.py"), "")
    write(os.path.join(project, "tests", "test_stats.py"), TESTS)
    write(os.path.join(project, ".gitignore"), "__pycache__/\n")
    git(project, "init", "-q")
    git(project, "add", ".")
    git(project, "commit", "-q", "-m", "fixture: seeded bug in mean()")
    commit = git(project, "rev-parse", "HEAD")
    os.makedirs(evidence_out)
    os.makedirs(state)
    profile = {
        "schemaVersion": "ah.profile.v1", "profileId": "ah06-pilot-fixture", "version": "1", "status": "APPROVED",
        "description": "Fixture profile for the AH-06 pilot only; approved by the person who requested the pilot.",
        "evidence": {"requiredKinds": ["test-results"], "requiredChecks": ["unit-tests"],
                     "policy": {"schemaVersion": "ah.policy.v1", "requiredClaims": ["outcome", "tests"], "requiredEvidenceKinds": ["test-results"],
                                "requiredChecks": ["unit-tests"], "requireExpectedIdentity": True}},
        "approvals": {"required": [{"action": "real_ai_workflow", "reason": "real Claude Code and Codex calls"}, {"action": "paid_api_call", "reason": "API-key execution is out of scope"}]},
        "roles": {"planner": {"read": ["**"], "write": [], "tools": ["read", "search"]}, "implementer": {"read": ["**"], "write": ["src/**"], "tools": ["read", "search", "edit", "write"]},
                  "reviewer": {"read": ["**"], "write": [], "tools": ["read", "search"]}, "verifier": {"read": [], "write": [], "tools": []}, "reporter": {"read": [], "write": [], "tools": ["read"]}},
        "protected": {"globs": ["tests/**", "verify/**", ".git/**"]},
        "commands": {"allowedExecutables": ["python"], "verify": [UNIT]},
    }
    profile_path = os.path.join(trusted, "profile.json")
    write(profile_path, json.dumps(profile, indent=2) + "\n")
    with open(profile_path, "rb") as handle:
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read())))
    h = "fake" if hosts == "fake" else None
    spec = {
        "schemaVersion": "ah.workflow.v1", "taskId": "pilot-task", "runId": "ah06-pilot-1", "projectId": "ah06-pilot", "projectRoot": project,
        "commit": {"sha": commit, "check": "git"}, "host": h or "claude",
        "hosts": {"planner": h or "claude", "implementer": h or "claude", "reviewer": h or "codex"},
        "steps": {"plan": {"enabled": True, "prompt": PLAN_PROMPT}, "implement": {"prompt": IMPLEMENT_PROMPT, "writeScope": ["src/**"]},
                  "review": {"mode": "conditional"}},
        "checks": {"profile": profile_path, "profileDigest": digest, "outputRoot": evidence_out},
        "budget": {"maxAgentCalls": max_calls, "maxRetries": max_retries, "maxWallSeconds": wall, "maxTokens": tokens, "maxCost": cost,
                   "costCurrency": "USD", "costSource": "hostReportedEstimate", "onUnknownUsage": on_unknown},
        "hostTimeoutSeconds": host_timeout,
    }
    write(os.path.join(base, "spec.json"), json.dumps(spec, indent=2) + "\n")
    return {"base": base, "project": project, "state": state, "spec": os.path.join(base, "spec.json"), "profile": profile_path, "profileDigest": digest, "commit": commit,
            "evidence": evidence_out}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--base", required=True)
    p.add_argument("--hosts", choices=("real", "fake"), default="real")
    p.add_argument("--on-unknown-usage", choices=("block", "allow"), default="block")
    args = p.parse_args(argv)
    print(json.dumps(prepare(args.base, args.hosts, on_unknown=args.on_unknown_usage), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
