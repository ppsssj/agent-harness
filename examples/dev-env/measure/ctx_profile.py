import json, glob, os, collections
roots = ["C:/Users/tt/.claude/projects", "D:/Users/박성진/.claude/projects"]
def proj_of(path):
    d = os.path.basename(os.path.dirname(path)).lower()
    for k in ("cogic", "peephole"):
        if k in d: return k
    return "other"
seen = {}
for root in roots:
    for p in glob.glob(root + "/**/*.jsonl", recursive=True):
        pr = proj_of(p)
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"usage"' not in line: continue
                try: e = json.loads(line)
                except ValueError: continue
                m = e.get("message") if isinstance(e, dict) else None
                if not isinstance(m, dict) or not isinstance(m.get("usage"), dict) or not m.get("id"): continue
                u = m["usage"]
                seen[(m["id"], e.get("requestId"))] = (pr, (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
                                                       u.get("cache_read_input_tokens") or 0, u.get("cache_creation_input_tokens") or 0, u.get("output_tokens") or 0)
bk = [(0, 50_000), (50_000, 100_000), (100_000, 200_000), (200_000, 400_000), (400_000, 10**12)]
for pr in ("cogic", "peephole", "other"):
    rows = [v for v in seen.values() if v[0] == pr]
    if not rows: continue
    n = len(rows); ctx = sorted(r[1] for r in rows); tot = sum(r[1] for r in rows); out = sum(r[4] for r in rows); cw = sum(r[3] for r in rows)
    print(f"\n== {pr}: {n} model responses | median context {ctx[n//2]:,} | p90 {ctx[int(n*.9)]:,} | max {ctx[-1]:,} | total input-side {tot:,} | cache write {cw:,} | output {out:,}")
    for lo, hi in bk:
        sel = [r for r in rows if lo <= r[1] < hi]
        print(f"   context {lo//1000:>4}k-{(hi//1000 if hi<10**11 else 'inf')!s:>4}k : {len(sel):5d} responses ({100*len(sel)/n:4.1f}%), {100*sum(r[1] for r in sel)/max(1,tot):5.1f}% of input-side tokens")
