#!/usr/bin/env python3
"""Per-response token analysis of one Claude Code stream-json log (the AH-14 U2b first run). Reads only the stored log; calls no AI.

A response is one assistant message id; its usage is taken from its last event (earlier events of the same id carry partial output counts). Tool results are matched to
their tool_use by id. Nothing is estimated: what the stream shows is reported as observed, what it does not show is said to be unknown.
Usage: analyze_stream.py STDOUT_LOG [--cap N] [--out report.json]
"""
import collections
import json
import sys

path = sys.argv[1]
cap = int(sys.argv[sys.argv.index("--cap") + 1]) if "--cap" in sys.argv else None
responses = collections.OrderedDict()  # id -> {usage, blocks}
results = {}  # tool_use_id -> chars
unparseable = 0
events = collections.Counter()
for raw in open(path, encoding="utf-8", errors="replace"):
    raw = raw.strip()
    if not raw.startswith("{"):
        continue
    try:
        ev = json.loads(raw)
    except Exception:
        unparseable += 1
        continue
    t = ev.get("type")
    events[t] += 1
    if t == "assistant":
        m = ev["message"]
        r = responses.setdefault(m["id"], {"usage": {}, "blocks": []})
        r["usage"] = m.get("usage") or r["usage"]
        for b in m.get("content", []):
            if b.get("type") == "tool_use" and all(x.get("id") != b["id"] for x in r["blocks"]):
                r["blocks"].append({"type": "tool_use", "id": b["id"], "name": b["name"], "input": b.get("input")})
            elif b.get("type") in ("thinking", "text") and not any(x["type"] == b["type"] for x in r["blocks"]):
                r["blocks"].append({"type": b["type"]})
    elif t == "user":
        for b in (ev.get("message") or {}).get("content", []) if isinstance(ev.get("message", {}).get("content"), list) else []:
            if b.get("type") == "tool_result":
                c = b.get("content")
                results[b["tool_use_id"]] = len(c) if isinstance(c, str) else len(json.dumps(c))

def target(inp):
    inp = inp or {}
    for k in ("file_path", "path", "pattern", "command"):
        if k in inp:
            return str(inp[k])[:90]
    return ""

rows, cum, prev_ctx = [], 0, 0
for i, (rid, r) in enumerate(responses.items(), 1):
    u = r["usage"]
    fresh, cr, cc, out = u.get("input_tokens", 0), u.get("cache_read_input_tokens", 0), u.get("cache_creation_input_tokens", 0), u.get("output_tokens", 0)
    ctx = fresh + cr + cc
    cum += ctx
    tools = [(b["name"], target(b["input"]), results.get(b["id"])) for b in r["blocks"] if b["type"] == "tool_use"]
    rows.append({"n": i, "context": ctx, "fresh": fresh, "cacheRead": cr, "cacheWrite": cc, "output": out, "growth": ctx - prev_ctx, "cumulativeInputSide": cum, "tools": tools})
    prev_ctx = ctx
tool_names = collections.Counter(t[0] for r in rows for t in r["tools"])
explore = [t for r in rows for t in r["tools"] if t[0] in ("Read", "Grep", "Glob")]
report = {"responses": rows, "events": dict(events), "unparseableLines": unparseable, "inputSideSum": cum, "outputObserved": sum(r["output"] for r in rows),
          "cacheReadSum": sum(r["cacheRead"] for r in rows), "cacheWriteSum": sum(r["cacheWrite"] for r in rows), "freshSum": sum(r["fresh"] for r in rows),
          "toolCalls": dict(tool_names), "exploreCalls": len(explore), "exploreResultChars": sum(t[2] or 0 for t in explore)}
if cap:
    crossing = next((r["n"] for r in rows if r["cumulativeInputSide"] >= cap), None)
    report["cap"] = cap
    report["firstResponseAtOrOverCap"] = crossing
    report["overshootTokens"] = cum - cap
    report["overshootPercent"] = round(100 * (cum - cap) / cap, 1)
if "--out" in sys.argv:
    json.dump(report, open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8"), indent=1)
print("resp  context   fresh  cacheRead cacheWrite  output  growth  cumulative  tools")
for r in rows:
    print("%4d %8d %7d %10d %10d %7d %7d %11d  %s" % (r["n"], r["context"], r["fresh"], r["cacheRead"], r["cacheWrite"], r["output"], r["growth"], r["cumulativeInputSide"],
                                                     "; ".join("%s %s%s" % (n, tg[-40:], " [%s chars]" % c if c else "") for n, tg, c in r["tools"])[:150]))
print({k: v for k, v in report.items() if k not in ("responses",)})
