import json, glob, os, collections
roots = ["C:/Users/tt/.claude/projects", "D:/Users/박성진/.claude/projects"]
big = ["CanvasPane.tsx", "scene.ts", "App.tsx", "analyze.ts", "Inspector.tsx", "CodeGraphPanel.ts", "obstacleRoute.ts"]
def rlen(c):
    if isinstance(c, str): return len(c)
    if isinstance(c, list): return sum(len(x.get("text", "")) if isinstance(x, dict) else 0 for x in c)
    return 0
tot_chars = 0; big_chars = collections.Counter(); big_calls = collections.Counter(); kinds = collections.Counter(); sessions = collections.defaultdict(set)
for root in roots:
    for p in glob.glob(root + "/**/*.jsonl", recursive=True):
        if "cogic" not in os.path.basename(os.path.dirname(p)).lower(): continue
        use = {}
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
                        inp = json.dumps(b.get("input") or {}, ensure_ascii=False)
                        hit = next((x for x in big if x in inp), None)
                        kind = b.get("name")
                        if kind == "Bash":
                            c = (b["input"].get("command") or "")
                            kind = "Bash:sed" if " sed " in " "+c else "Bash:grep" if "grep" in c else "Bash:cat" if " cat " in " "+c else "Bash:other"
                        if kind == "Read" and hit:
                            i = b["input"]; kind = "Read:range" if (i.get("offset") or i.get("limit")) else "Read:whole"
                        use[b.get("id")] = (hit, kind)
                    elif b.get("type") == "tool_result":
                        n = rlen(b.get("content")); tot_chars += n
                        u = use.get(b.get("tool_use_id"))
                        if u and u[0]:
                            big_chars[u[0]] += n; big_calls[u[0]] += 1; kinds[u[1]] += n; sessions[u[0]].add(p)
bt = sum(big_chars.values())
print(f"Cogic logs: all tool-result chars {tot_chars:,}; tool calls that mention one of the 7 large files: {sum(big_calls.values())} calls, {bt:,} chars = {100*bt/tot_chars:.1f}% of all tool-result chars")
for k, v in big_chars.most_common(): print(f"  {k:20s} calls {big_calls[k]:4d} chars {v:9,d} sessions {len(sessions[k])}")
print("by access kind:", {k: f"{v:,}" for k, v in kinds.most_common()})
