#!/usr/bin/env python3
"""Write or verify the SHA-256 freeze of AH-11 Q3 unit 1. Calls no AI. Usage: freeze.py --write | --check"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
FILES = [
    "examples/ah11/q3u1/task.py",
    "examples/ah11/q3u1/acceptance.test.ts",
    "examples/ah11/q3u1/run_acceptance.py",
    "examples/ah11/q3u1/reference/jsxPropsProjection.ts",
    "docs/AH_11_Q3_PROPS_SPEC.md",
    "tools/agent_harness/runner.py",
    "profiles/cogic/profile.json",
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
