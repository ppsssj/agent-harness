#!/usr/bin/env python3
"""Per-session context statistics from local Claude Code logs (no AI, numbers only; no message content is printed).

  session_context_stats.py [--project SUBSTR] [--since YYYYMMDD] [--until YYYYMMDD] [--session ID_PREFIX] [--json] [--roots DIR ...]

For each session (one .jsonl file): responses, first/last activity, peak and median context (input + cache read + cache write per response), input-side tokens by class,
the share of input-side tokens spent in responses whose context exceeded 400k (and 200k), compaction boundaries, and a re-discovery proxy: tool-result characters and Read calls
in the first 20 responses, plus Reads of files that an EARLIER session of the same project had already read (cross-session repeats). Dates use the local time zone.
Deduplication of responses: (message id, request id). Costs are not computed (list-price estimates are not billing and the plan's real quota is not observable).
"""
import argparse, collections, datetime, glob, json, os, sys

DEFAULT_ROOTS = ["C:/Users/tt/.claude/projects", "D:/Users/박성진/.claude/projects"]


def local_day(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%Y%m%d")


def rlen(c):
    if isinstance(c, str):
        return len(c)
    if isinstance(c, list):
        return sum(len(x.get("text", "")) if isinstance(x, dict) else 0 for x in c)
    return 0


def analyse(path):
    resp, results_first20, reads, order, compactions = {}, 0, [], 0, 0
    use = {}
    first = last = None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if "compact_boundary" in line:
                compactions += 1
            if '"usage"' not in line and '"tool_use"' not in line and '"tool_result"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            ts = e.get("timestamp")
            if ts:
                first = first or ts
                last = ts
            m = e.get("message")
            if not isinstance(m, dict):
                continue
            u = m.get("usage")
            if isinstance(u, dict) and m.get("id"):
                key = (m["id"], e.get("requestId"))
                if key not in resp:
                    order += 1
                resp[key] = (order, (u.get("input_tokens") or 0), (u.get("cache_read_input_tokens") or 0), (u.get("cache_creation_input_tokens") or 0), (u.get("output_tokens") or 0))
            if isinstance(m.get("content"), list):
                for b in m["content"]:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use":
                        use[b.get("id")] = (order, b.get("name"), b.get("input") or {})
                        if b.get("name") == "Read" and (b.get("input") or {}).get("file_path"):
                            reads.append(os.path.normcase(b["input"]["file_path"]))
                    elif b.get("type") == "tool_result":
                        o = use.get(b.get("tool_use_id"))
                        if o and o[0] <= 20:
                            results_first20 += rlen(b.get("content"))
    rows = list(resp.values())
    return {"rows": rows, "first": first, "last": last, "reads": reads, "results_first20": results_first20, "compactions": compactions,
            "reads_first20": sum(1 for _ in [r for r in reads[:1]])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project"); ap.add_argument("--since"); ap.add_argument("--until"); ap.add_argument("--session"); ap.add_argument("--json", action="store_true")
    ap.add_argument("--roots", nargs="*", default=DEFAULT_ROOTS)
    a = ap.parse_args()
    files = []
    for root in a.roots:
        files += glob.glob(root + "/**/*.jsonl", recursive=True)
    sessions = []
    for p in files:
        proj = os.path.basename(os.path.dirname(p))
        if a.project and a.project.lower() not in proj.lower():
            continue
        if a.session and not os.path.basename(p).startswith(a.session):
            continue
        s = analyse(p)
        if not s["rows"] or not s["first"]:
            continue
        s.update(project=proj, session=os.path.basename(p)[:8], path=p)
        sessions.append(s)
    sessions.sort(key=lambda s: s["first"])
    seen_reads = collections.defaultdict(set)
    out = []
    for s in sessions:
        d0, d1 = local_day(s["first"]), local_day(s["last"])
        if (a.since and d1 < a.since) or (a.until and d0 > a.until):
            continue
        ctx = sorted(r[1] + r[2] + r[3] for r in s["rows"])
        tot = sum(r[1] + r[2] + r[3] for r in s["rows"]); n = len(ctx)
        over = lambda t: sum(r[1] + r[2] + r[3] for r in s["rows"] if r[1] + r[2] + r[3] > t)
        prior = seen_reads[s["project"]]
        repeat = sum(1 for r in s["reads"] if r in prior)
        seen_reads[s["project"]].update(s["reads"])
        first20 = [r for r in s["rows"] if r[0] <= 20]
        out.append({"project": s["project"], "session": s["session"], "first": s["first"][:16], "last": s["last"][:16], "responses": n, "peakContext": ctx[-1], "medianContext": ctx[n // 2],
                    "inputSideTokens": tot, "freshInput": sum(r[1] for r in s["rows"]), "cacheRead": sum(r[2] for r in s["rows"]), "cacheWrite": sum(r[3] for r in s["rows"]),
                    "output": sum(r[4] for r in s["rows"]), "shareAbove400k": round(over(400_000) / tot, 3) if tot else 0, "shareAbove200k": round(over(200_000) / tot, 3) if tot else 0,
                    "compactions": s["compactions"], "first20InputSide": sum(r[1] + r[2] + r[3] for r in first20), "first20ToolResultChars": s["results_first20"],
                    "readCalls": len(s["reads"]), "readsOfFilesReadInEarlierSessions": repeat})
    if a.json:
        print(json.dumps(out, indent=1))
        return
    print(f"{'project':34s} {'sess':8s} {'first':16s} {'resp':>5s} {'peak':>8s} {'median':>8s} {'inTok(M)':>8s} {'>400k':>6s} {'>200k':>6s} {'cmpct':>5s} {'1st20 chars':>11s} {'reads':>5s} {'xsess rep':>9s}")
    for o in out:
        print(f"{o['project'][:34]:34s} {o['session']:8s} {o['first']:16s} {o['responses']:5d} {o['peakContext']:8,d} {o['medianContext']:8,d} {o['inputSideTokens']/1e6:8.1f} {100*o['shareAbove400k']:5.0f}% {100*o['shareAbove200k']:5.0f}% {o['compactions']:5d} {o['first20ToolResultChars']:11,d} {o['readCalls']:5d} {o['readsOfFilesReadInEarlierSessions']:9d}")


if __name__ == "__main__":
    main()
