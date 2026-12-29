"""A small shared budget for the AH-09 real calls: at most 11 calls and 450,000 known tokens in total, kept outside the repository.

Checked before every call that this evaluation makes outside the controller; the controller's own per-run budgets apply on top. An UNKNOWN usage is
recorded as unknown and blocks the next call, never counted as zero.
"""
import json
import os

LIMIT_TOKENS = 450000
LIMIT_CALLS = 11


def load(path):
    if not os.path.exists(path):
        return {"limitTokens": LIMIT_TOKENS, "limitCalls": LIMIT_CALLS, "knownTokens": 0, "calls": 0, "unknownCalls": 0, "entries": []}
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def remaining(path):
    data = load(path)
    return {"tokens": data["limitTokens"] - data["knownTokens"], "calls": data["limitCalls"] - data["calls"], "unknownCalls": data["unknownCalls"]}


def may_start(path, need_tokens=1000):
    left = remaining(path)
    if left["unknownCalls"]:
        return False, "A_PREVIOUS_CALL_HAD_UNKNOWN_USAGE"
    if left["calls"] < 1:
        return False, "CALL_LIMIT_REACHED"
    if left["tokens"] < need_tokens:
        return False, "TOKEN_BUDGET_EXHAUSTED"
    return True, None


def record(path, label, known_tokens, calls=1):
    """known_tokens is None when the usage is UNKNOWN."""
    data = load(path)
    data["calls"] += calls
    if known_tokens is None:
        data["unknownCalls"] += 1
    else:
        data["knownTokens"] += known_tokens
    data["entries"].append({"label": label, "knownTokens": known_tokens, "calls": calls})
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(data, indent=2) + "\n")
    return data
