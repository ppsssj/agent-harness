import json, glob, os, re, collections
roots = ["C:/Users/tt/.claude/projects", "D:/Users/박성진/.claude/projects"]
# measured reduction ratios (RTK output vs native-in-Claude-Code output); 0 = no gain, negative = larger; classes not measured or not rewritten get 0
RATIO = {"vitest": 0.67, "git log": 0.79, "git status": 0.54, "git diff": 0.16, "lint": 0.35, "tsc": 0.0, "prettier": 0.0, "grep": 0.0, "cat/read": 0.0, "sed": 0.0, "npm test (not rewritten)": 0.0, "other": 0.0}
def cls(cmd):
    c = cmd.lower()
    if re.search(r"\bnpm (run )?(-s )?test\b", c) and "vitest" not in c: return "npm test (not rewritten)"
    if re.search(r"\b(vitest|jest)\b", c): return "vitest"
    if re.search(r"git (-c \S+ )*log\b", c): return "git log"
    if re.search(r"git (-c \S+ )*status\b", c): return "git status"
    if re.search(r"git (-c \S+ )*diff\b", c): return "git diff"
    if re.search(r"\btsc\b|typecheck", c): return "tsc"
    if re.search(r"eslint|\bnpm (run )?(-s )?lint\b", c): return "lint"
    if "prettier" in c or "format:check" in c: return "prettier"
    if re.search(r"\bgrep\b|\brg\b", c): return "grep"
    if re.search(r"\bcat\b|\bhead\b|\btail\b", c): return "cat/read"
    if re.search(r"\bsed\b", c): return "sed"
    return "other"
def rlen(c):
    if isinstance(c, str): return len(c)
    if isinstance(c, list): return sum(len(x.get("text", "")) if isinstance(x, dict) else 0 for x in c)
    return 0
tot = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0])); alltool = collections.Counter()
for root in roots:
    for p in glob.glob(root + "/**/*.jsonl", recursive=True):
        proj = "cogic" if "cogic" in os.path.basename(os.path.dirname(p)).lower() else "peephole" if "peephole" in os.path.basename(os.path.dirname(p)).lower() else "other"
        if proj == "other": continue
        use = {}
        for line in open(p, encoding="utf-8", errors="replace"):
            if '"tool_use"' not in line and '"tool_result"' not in line: continue
            try: e = json.loads(line)
            except ValueError: continue
            m = e.get("message") if isinstance(e, dict) else None
            if not isinstance(m, dict) or not isinstance(m.get("content"), list): continue
            for b in m["content"]:
                if not isinstance(b, dict): continue
                if b.get("type") == "tool_use": use[b.get("id")] = (b.get("name"), (b.get("input") or {}).get("command") or "")
                elif b.get("type") == "tool_result":
                    u = use.get(b.get("tool_use_id")); n = rlen(b.get("content")); alltool[proj] += n
                    if u and u[0] == "Bash":   # the RTK hook matches the Bash tool only
                        k = cls(u[1]); tot[proj][k][0] += 1; tot[proj][k][1] += n
for proj in ("cogic", "peephole"):
    bash = sum(v[1] for v in tot[proj].values()); save = sum(v[1] * RATIO.get(k, 0) for k, v in tot[proj].items())
    print(f"\n== {proj}: all tool-result chars {alltool[proj]:,}; Bash tool results {bash:,} ({100*bash/alltool[proj]:.0f}%); RTK upper-bound saving {int(save):,} chars = {100*save/alltool[proj]:.1f}% of all tool-result chars")
    for k, v in sorted(tot[proj].items(), key=lambda kv: -kv[1][1])[:8]: print(f"   {k:26s} calls {v[0]:4d}  chars {v[1]:9,d}  ratio {RATIO.get(k,0):.2f}  saving {int(v[1]*RATIO.get(k,0)):8,d}")
