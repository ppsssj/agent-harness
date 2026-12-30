import json, re, sys
sys.path.insert(0, "C:/dev/harness-runs/serena-s0")
from queries import build, truth, ROOT
Q = build(); rp = json.load(open("C:/dev/harness-runs/serena-s0/serena_repl.json", encoding="utf-8")); tl = json.load(open("C:/dev/harness-runs/serena-s0/serena_tools.json", encoding="utf-8"))
bl = json.load(open("C:/dev/harness-runs/serena-s0/baselines.json", encoding="utf-8"))
sr = {x["id"]: x for x in rp["queries"]}; st = {x["id"]: x for x in tl["queries"]}
norm = lambda t: re.sub(r"\s+", "", t)
def decode(t):
    """Serena returns JSON text; decode it so quotes/backslashes are not escaped when comparing with source text."""
    try: obj = json.loads(t)
    except ValueError: return t
    out = []
    def walk(o):
        if isinstance(o, str): out.append(o)
        elif isinstance(o, dict):
            for k, v in o.items(): out.append(str(k)); walk(v)
        elif isinstance(o, list):
            for v in o: walk(v)
    walk(obj); return "\n".join(out)
def body_ok(q, text):
    lines = open(ROOT + q["rel"], encoding="utf-8", errors="replace").read().split("\n")[q["s"] - 1:q["e"]]
    cand = [l.strip() for l in lines if len(l.strip()) >= 12]
    if not cand: return None
    pick = sorted({0, len(cand) - 1, *range(0, len(cand), max(1, len(cand) // 10))}); t = norm(text)
    hit = sum(1 for i in pick if norm(cand[i]) in t); return hit / len(pick)
def names(rel, depth):
    return sorted({s["path"].split("/")[-1] for s in truth[rel]["symbols"] if s["path"].count("/") <= depth and s["kind"] in ("function", "class", "interface", "type", "enum", "variable", "method")})
def lsp_names(outline): return {m.group(1) for m in re.finditer(r"^\s*\w+ (\S+) \d+-\d+$", outline, re.M)}
rows = []; agg = {}
missing_examples = {}
for q in Q:
    b = bl[q["id"]]; s = sr[q["id"]]; cat = q["kind"] if q["kind"] != "body" else q["level"]; text = decode(s["text"]); row = {"id": q["id"], "cat": cat, "serena": s["bytes"], "secs": s["seconds"]}
    if q["kind"] == "overview":
        ast0 = {n for n in names(q["rel"], 0)}; ast1 = {n for n in names(q["rel"], 1)}; lspn = lsp_names(b["lspOutline"])
        w = lambda n: re.search(r"(?<![\w$])%s(?![\w$])" % re.escape(n), text) is not None
        row["lsp"] = b["lspOutlineBytes"]; row["grep"] = b["grepOutlineBytes"]
        missing_examples[q["id"]] = sorted(n for n in lspn if not w(n))[:12]
        kinds = {}
        for m in re.finditer(r"^\s*(\w+) (\S+) \d+-\d+$", b["lspOutline"], re.M): kinds[m.group(2)] = m.group(1)
        row["missingKinds"] = {k: sum(1 for n in lspn if not w(n) and kinds.get(n) == k) for k in set(kinds.values())}
        row["acc"] = "top-level recall vs AST %d/%d; depth-1 vs AST %d/%d; vs LSP-visible names %d/%d" % (sum(w(n) for n in ast0), len(ast0), sum(w(n) for n in ast1), len(ast1), sum(w(n) for n in lspn), len(lspn))
    elif q["kind"] == "body":
        ok = body_ok(q, text); row["lsp"] = b["lspOutlineBytes"] + b["oracleRangeBytes"]; row["grep"] = b["grepNameBytes"] + b["oracleRangeBytes"]; row["oracleRange"] = b["oracleRangeBytes"]
        row["acc"] = "body lines found %.0f%%%s" % (100 * (ok or 0), " (output is a size-limit notice)" if s["bytes"] < 400 else "")
    else:
        from urllib.parse import unquote
        rel = lambda f: unquote(f).replace("\\", "/").split("/cogic/")[-1]
        files = {rel(f) for f in re.findall(r"[\w./\\:%-]+\.tsx?", text)}; lf = {rel(f) for f in b["lspRefFiles"]}; gf = {rel(f) for f in b["grepRefFiles"]}
        row["lsp"] = b["lspRefBytes"]; row["grep"] = b["grepRefBytes"]
        row["acc"] = "files: serena %d, LSP %d, grep %d; serena-in-LSP %d, LSP-in-serena %d" % (len(files), len(lf), len(gf), len(files & lf), len(lf & files))
    rows.append(row); a = agg.setdefault(cat, {"n": 0, "serena": 0, "lsp": 0, "grep": 0}); a["n"] += 1; a["serena"] += row["serena"]; a["lsp"] += row.get("lsp", 0); a["grep"] += row.get("grep", 0)
    assert st[q["id"]]["bytes"] == s["bytes"], "modes differ"
print("%-52s %-7s %8s %8s %8s  %s" % ("query", "cat", "serena", "LSP+rng", "grep+rng", "accuracy"))
for r in rows: print("%-52s %-7s %8d %8d %8d  %s" % (r["id"][:52], r["cat"], r["serena"], r.get("lsp", 0), r.get("grep", 0), r["acc"]))
print("\nAGGREGATE bytes per category (sum over queries)"); 
for c, a in agg.items(): print("  %-7s n=%d  serena %8d | LSP+oracle-range %8d | grep+oracle-range %8d" % (c, a["n"], a["serena"], a["lsp"], a["grep"]))
print("\nserena modes identical bytes for all 20 queries; latency repl/tools sum (warm second run) %.1fs / %.1fs; cold first run first-call 1.0s" % (sum(x["seconds"] for x in rp["queries"]), sum(x["seconds"] for x in tl["queries"])))
print("repl: tool list %s B + initial instructions %s B; tools: tool list %s B (%d tools); RSS repl %s MB %s; tools %s MB" % (rp["toolList"]["bytes"], rp.get("initialInstructionsBytes"), tl["toolList"]["bytes"], tl["toolList"]["count"], rp["rssTotalMB"], rp["rssMB"], tl["rssTotalMB"]))
print("server init %.1fs / %.1fs" % (rp["serverInitSeconds"], tl["serverInitSeconds"]))
print("\ngiant symbol output:", sr["top:CanvasPane"]["text"][:260].replace("\n", " | "))
for d in rp.get("diagnostic", []): print("\nDIAG", d["what"], d["bytes"], "B", d["seconds"], "s; onMessage context:", [c.replace("\n", " | ")[:230] for c in d["onMessageContext"]])
