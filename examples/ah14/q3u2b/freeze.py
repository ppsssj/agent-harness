#!/usr/bin/env python3
"""Write or verify the SHA-256 freeze of AH-14 Q3 unit 2b. Calls no AI. Usage: freeze.py --write | --check"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
FILES = [
    "examples/ah14/q3u2b/task.py",
    "examples/ah14/q3u2b/acceptance.test.ts",
    "examples/ah14/q3u2b/run_acceptance.py",
    "examples/ah14/q3u2b/validate_acceptance.py",
    "examples/ah14/q3u2b/reference/jsxPropsEdgeLabel.ts",
    "examples/ah14/q3u2b/make_profile_and_spec.py",
    "examples/ah14/q3u2b/visual/cogic_session.mjs",
    "examples/ah14/q3u2b/visual/acceptance_ui.mjs",
    "examples/ah14/q3u2b/visual/fingerprint.mjs",
    "examples/ah14/q3u2b/visual/compare_fingerprints.py",
    "examples/ah14/q3u2b/visual/frames.mjs",
    "examples/ah14/q3u2b/visual/resource_guard.py",
    "docs/AH_14_Q3_U2B_PLAN.md",
    "profiles/cogic/profile.v0.4.0-q3b.json",
    "tools/agent_harness/runner.py",
    "tools/agent_harness/workflow/controller.py",
]


def digest(rel):
    with open(os.path.join(ROOT, *rel.split("/")), "rb") as fh:
        data = fh.read().replace(b"\r\n", b"\n")  # line-ending independent
    return hashlib.sha256(data).hexdigest()


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "--check"
    path = os.path.join(HERE, "FREEZE.json")
    current = {rel: digest(rel) for rel in FILES}
    if mode == "--write":
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps({"algorithm": "sha256 (CRLF normalised to LF)", "files": current}, indent=2) + "\n")
        print("written", len(current))
        return 0
    with open(path, encoding="utf-8") as fh:
        frozen = json.load(fh)["files"]
    bad = [rel for rel in FILES if frozen.get(rel) != current[rel]]
    for rel in bad:
        print("CHANGED", rel)
    print("OK" if not bad else "FROZEN FILES CHANGED")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
