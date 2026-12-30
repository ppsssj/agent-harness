import json, glob, os, collections, sys
roots = ["C:/Users/tt/.claude/projects", "D:/Users/박성진/.claude/projects"]
def proj_of(path):
    d = os.path.basename(os.path.dirname(path)).lower()
    for k in ("cogic", "peephole"):
        if k in d: return k
    return "other"
use = {}       # tool_use_id -> (project, session, tool, key)
stats = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))   # project -> tool -> [calls, result_chars]
reads = collections.defaultdict(lambda: collections.Counter())  # project -> counters
sess_reads = {}
files = 0
def rlen(c):
    if isinstance(c, str): return len(c)
    if isinstance(c, list): return sum(len(x.get("text", "")) if isinstance(x, dict) else len(str(x)) for x in c)
    return 0
for root in roots:
    for p in glob.glob(root + "/**/*.jsonl", recursive=True):
        files += 1; proj = proj_of(p); sid = os.path.basename(p)
        seen_read = set()
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"tool_use"' not in line and '"tool_result"' not in line: continue
                try: e = json.loads(line)
                except ValueError: continue
                m = e.get("message") if isinstance(e, dict) else None
                if not isinstance(m, dict) or not isinstance(m.get("content"), list): continue
                for b in m["content"]:
                    if not isinstance(b, dict): continue
                    if b.get("type") == "tool_use":
                        name = b.get("name", "?"); inp = b.get("input") or {}
                        key = name
                        if name == "Bash":
                            cmd = (inp.get("command") or "").strip().split()
                            key = "Bash:" + (cmd[0] if cmd else "?")
                            if cmd[:1] == ["npm"] or cmd[:1] == ["npx"]: key = "Bash:" + " ".join(cmd[:3])[:24]
                        if name == "Read":
                            fp = inp.get("file_path", "")
                            whole = not (inp.get("offset") or inp.get("limit"))
                            reads[proj]["read_calls"] += 1
                            reads[proj]["read_whole"] += 1 if whole else 0
                            if (sid, fp) in seen_read: reads[proj]["read_repeat_same_file"] += 1
                            seen_read.add((sid, fp))
                        use[b.get("id")] = (proj, name if not name.startswith("mcp__") else "mcp", key)
                    elif b.get("type") == "tool_result":
                        u = use.get(b.get("tool_use_id"))
                        if not u: continue
                        proj_, name, key = u
                        s = stats[proj_][key]; s[0] += 1; s[1] += rlen(b.get("content"))
print("files", files)
for proj in ("cogic", "peephole", "other"):
    tot_calls = sum(v[0] for v in stats[proj].values()); tot_chars = sum(v[1] for v in stats[proj].values())
    print(f"\n== {proj}: tool results {tot_calls} calls, {tot_chars:,} chars (~{tot_chars//4:,} tokens if all enter context once)")
    rows = sorted(stats[proj].items(), key=lambda kv: -kv[1][1])[:9]
    for k, (c, ch) in rows:
        print(f"  {k:28s} calls {c:6d}  chars {ch:12,d}  share {100*ch/max(1,tot_chars):5.1f}%  avg {ch//max(1,c):7,d}")
    r = reads[proj]
    if r["read_calls"]:
        print(f"  Read: {r['read_calls']} calls, {r['read_whole']} whole-file ({100*r['read_whole']/r['read_calls']:.0f}%), {r['read_repeat_same_file']} repeat reads of a file already read in the same session ({100*r['read_repeat_same_file']/r['read_calls']:.0f}%)")
