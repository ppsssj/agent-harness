import asyncio, json, re, sys, time, psutil
sys.path.insert(0, "C:/dev/harness-runs/serena-s0")
from serena_client import run, text_of
from queries import build
mode = sys.argv[1]  # repl | tools
Q = build()
def repl_code(q):
    if q["kind"] == "overview": return 's.lsp.get_symbols_overview(%r, depth=%d)' % (q["rel"], q["depth"])
    if q["kind"] == "body": return 's.lsp.find_symbol(%r, relative_path=%r, include_body=True)' % (q["pattern"], q["rel"])
    return 's.lsp.find_referencing_symbols(%r, %r)' % (q["path"], q["rel"])
def tool_call(q):
    if q["kind"] == "overview": return "get_symbols_overview", {"relative_path": q["rel"], "depth": q["depth"]}
    if q["kind"] == "body": return "find_symbol", {"name_path_pattern": q["pattern"], "relative_path": q["rel"], "include_body": True}
    return "find_referencing_symbols", {"name_path": q["path"], "relative_path": q["rel"]}
async def go(s, t_init):
    res = {"mode": mode, "serverInitSeconds": round(t_init, 2), "queries": []}
    tl = await s.list_tools()
    res["toolList"] = {"count": len(tl.tools), "bytes": sum(len(json.dumps({"name": t.name, "description": t.description, "inputSchema": t.input_schema})) for t in tl.tools)}
    session = None
    if mode == "repl":
        ii = text_of(await s.call_tool("initial_instructions", {})); res["initialInstructionsBytes"] = len(ii.encode())
        session = re.search(r"session id is `([^`]+)`", ii).group(1)
    for i, q in enumerate(Q):
        t = time.time()
        if mode == "repl": r = await s.call_tool("serena_repl", {"session": session, "code": repl_code(q)})
        else:
            name, args = tool_call(q); r = await s.call_tool(name, args)
        dt = time.time() - t; txt = text_of(r)
        res["queries"].append({"id": q["id"], "seconds": round(dt, 2), "bytes": len(txt.encode("utf-8")), "isError": bool(r.is_error), "text": txt, "first": i == 0})
        print("%-42s %6.2fs %9d B err=%s" % (q["id"], dt, len(txt.encode()), r.is_error), flush=True)
    if mode == "repl":
        for depth in (2, 3):
            t = time.time(); r = await s.call_tool("serena_repl", {"session": session, "code": 's.lsp.get_symbols_overview("webview-ui/src/App.tsx", depth=%d)' % depth}); txt = text_of(r)
            res.setdefault("diagnostic", []).append({"what": "overview App.tsx depth %d" % depth, "seconds": round(time.time() - t, 2), "bytes": len(txt.encode()), "onMessageContext": [txt[max(0, m.start() - 160): m.end() + 40] for m in re.finditer("onMessage", txt)][:2]})
    kids = psutil.Process().children(recursive=True); rss = {}
    for k in kids:
        try: rss[k.name()] = rss.get(k.name(), 0) + k.memory_info().rss
        except psutil.Error: pass
    res["rssMB"] = {k: round(v / 1e6) for k, v in rss.items()}; res["rssTotalMB"] = round(sum(rss.values()) / 1e6)
    return res
extra = ["--agent-interface", "tools"] if mode == "tools" else []
out = asyncio.run(run(go, extra))
json.dump(out, open("C:/dev/harness-runs/serena-s0/serena_%s.json" % mode, "w", encoding="utf-8"))
print("init %.1fs | tool list %s | rss total %s MB %s" % (out["serverInitSeconds"], out["toolList"], out["rssTotalMB"], out["rssMB"]))
