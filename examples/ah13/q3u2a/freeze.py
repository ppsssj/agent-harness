#!/usr/bin/env python3
"""Write or verify the SHA-256 freeze of AH-13 Q3 unit 2a. Calls no AI. Usage: freeze.py --write | --check"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
FILES = [
    "examples/ah13/q3u2a/task.py",
    "examples/ah13/q3u2a/acceptance.test.ts",
    "examples/ah13/q3u2a/run_acceptance.py",
    "examples/ah13/q3u2a/validate_acceptance.py",
    "examples/ah13/q3u2a/reference/jsxPropsLabel.ts",
    "docs/AH_13_Q3_U2_PLAN.md",
    "profiles/cogic/profile.v0.3.0-q3.json",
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
