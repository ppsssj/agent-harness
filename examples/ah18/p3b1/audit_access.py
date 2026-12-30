#!/usr/bin/env python3
"""Audit the tool calls of one run for access to forbidden material. Reads stream-json (Claude Code `--output-format stream-json`) logs.

Usage: audit_access.py --worktree DIR [--forbid TEXT ...] [--report FILE] LOG [LOG ...]

Verdicts: INVALID (a tool call input mentions a forbidden item; the run is discarded), REVIEW (an absolute path outside the worktree and the allowed
roots; a person decides), VALID_NO_VIOLATION_OBSERVED. LIMITS, stated in every report: only tool-call inputs the host logged are read; a shell command
can build a path at run time; the host's own reads are not logged. "No violation observed" is NOT evidence of isolation.
"""
import argparse
import json
import os
import re
import sys

DEFAULT_FORBID = ("dev/evidence", "evidence/peephole", "harness-runs", "p3b1workermetricsacceptance", "evaluate.mjs", "mutate.mjs", "task_spec", "task_prompt",
                  ".claude/projects", ".claude/transcripts", "u4-private", "reference/workermetrics", "sha256sums")
ABS = re.compile(r"(?:[A-Za-z]:[\\/]|(?<![\w.])/(?:users|home|c|d|e|mnt|tmp|var|etc|opt)/)[^\s\"'`|;&<>)]*", re.I)
ALLOWED_ABS = ("program files", "nodejs", "/appdata/", "/.npm", "/node_modules", "/tmp", "/temp", "nul", "/dev/null")


def norm(text):
    return text.replace("\\", "/").lower()


def flatten(value):
    """All string values of a tool input as plain text (so a Windows path is not seen with doubled JSON backslashes)."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(flatten(v) for v in value.values())
    if isinstance(value, list):
        return "\n".join(flatten(v) for v in value)
    return "" if value is None else str(value)


def tool_calls(data):
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) and event.get("type") == "assistant" else None
        for block in (message or {}).get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                yield block.get("name"), block.get("input")


def audit(logs, worktree, forbid=()):
    root = norm(os.path.abspath(worktree)).rstrip("/") + "/"
    items = [norm(f) for f in tuple(DEFAULT_FORBID) + tuple(forbid)]
    hits, review, calls = [], [], 0
    for log in logs:
        with open(log, "rb") as handle:
            for name, tool_input in tool_calls(handle.read()):
                calls += 1
                plain = flatten(tool_input)
                text = norm(plain).replace(root.rstrip("/"), "<wt>")  # a path inside the run's own worktree is legitimate, whatever its parent directories are called
                for item in items:
                    if item in text:
                        hits.append({"log": os.path.basename(log), "tool": name, "forbidden": item, "input": text[:300]})
                for path in ABS.findall(plain):
                    p = norm(path)
                    if not (p.startswith(root) or p.rstrip("/") + "/" == root or any(a in p for a in ALLOWED_ABS)):
                        review.append({"log": os.path.basename(log), "tool": name, "path": path[:200]})
    verdict = "INVALID" if hits else ("REVIEW" if review else "VALID_NO_VIOLATION_OBSERVED")
    return {"verdict": verdict, "toolCallsRead": calls, "forbiddenHits": hits, "outsideWorktreePaths": review,
            "limits": "tool-call inputs only; shell commands can build paths at run time; host-internal reads are not logged; no violation observed is not evidence of isolation"}


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--worktree", required=True)
    p.add_argument("--forbid", nargs="*", default=[])
    p.add_argument("--report")
    p.add_argument("logs", nargs="+")
    a = p.parse_args(argv)
    out = audit(a.logs, a.worktree, a.forbid)
    text = json.dumps(out, indent=2)
    if a.report:
        with open(a.report, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    print(text)
    return {"INVALID": 3, "REVIEW": 2}.get(out["verdict"], 0)


if __name__ == "__main__":
    sys.exit(main())
