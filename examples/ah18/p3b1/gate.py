#!/usr/bin/env python3
"""A+ Stop-hook gate: run the four repository checks and the scope check; block the stop (exit 2, failure tail on stderr) up to MAX_CONTINUATIONS times.

Environment: AH_GATE_STATE (counter file, outside the worktree), AH_GATE_MAX (default 2). Reads the hook JSON on stdin only to honour stop_hook_active.
The gate is deliberately simple: no retry feedback shaping, no review, no budget. Anything it cannot run is reported on stderr and the stop is allowed.
"""
import json
import os
import subprocess
import sys

CHECKS = (["npm", "run", "-s", "format:check"], ["npm", "run", "-s", "lint"], ["npm", "run", "-s", "typecheck"], ["npm", "test"])
ALLOWED = ("services/preview-worker/workerMetrics.ts",)
ALLOWED_PREFIX = ("tests/previewWorkerMetrics",)


def scope_violations(porcelain):
    bad = []
    for line in porcelain.splitlines():
        path = line[3:].strip().strip('"').replace("\\", "/")
        if path and path not in ALLOWED and not path.startswith(ALLOWED_PREFIX) and not path.startswith("node_modules/"):
            bad.append(path)
    return bad


def main():
    state = os.environ.get("AH_GATE_STATE")
    limit = int(os.environ.get("AH_GATE_MAX", "2"))
    used = int(open(state).read() or 0) if state and os.path.exists(state) else 0
    if used >= limit:
        return 0
    problems = []
    status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    bad = scope_violations(status.stdout)
    if bad:
        problems.append("Files outside the allowed set were changed: " + ", ".join(bad[:10]) + ". Revert them.")
    for argv in CHECKS:
        done = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace", shell=(os.name == "nt"))
        if done.returncode:
            problems.append("`%s` failed (exit %d):\n%s" % (" ".join(argv), done.returncode, (done.stdout + done.stderr)[-1500:]))
    if not problems:
        return 0
    if state:
        with open(state, "w") as handle:
            handle.write(str(used + 1))
    sys.stderr.write("Verification gate (attempt %d of %d): fix the following before finishing.\n\n%s\n" % (used + 1, limit, "\n\n".join(problems)))
    return 2


if __name__ == "__main__":
    sys.exit(main())
