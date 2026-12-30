#!/usr/bin/env python3
"""Compose the pilot prompt: the frozen TASK_PROMPT.md byte for byte, then the access rules. Prints the SHA-256 of both parts and the result.

Usage: compose_prompt.py FROZEN_TASK_PROMPT.md OUT.md
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    with open(sys.argv[1], "rb") as handle:
        frozen = handle.read()
    with open(os.path.join(HERE, "access_rules.txt"), "rb") as handle:
        rules = handle.read()
    with open(sys.argv[2], "wb") as handle:
        handle.write(frozen + rules)
    h = lambda b: hashlib.sha256(b).hexdigest()
    print({"frozenSha256": h(frozen), "rulesSha256": h(rules), "composedSha256": h(frozen + rules)})


if __name__ == "__main__":
    main()
