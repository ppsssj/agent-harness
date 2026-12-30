import json, os, re, subprocess, sys, time, threading, queue
sys.path.insert(0, "C:/dev/harness-runs/serena-s0")
from queries import build, truth, ROOT
BS = chr(92)
Q = build()
KIND = {1: "file", 2: "module", 3: "namespace", 4: "package", 5: "class", 6: "method", 7: "property", 8: "field", 9: "constructor", 10: "enum", 11: "interface", 12: "function", 13: "variable", 14: "constant"}
def read_lines(rel, s, e):
    L = open(ROOT + rel, encoding="utf-8", errors="replace").read().split("\n")
    return "\n".join(L[s - 1:e]) + "\n"
# ---------------- LSP (the language server that Claude Code's LSP plugin uses) ----------------
class Lsp:
    def __init__(self):
        self.p = subprocess.Popen("typescript-language-server --stdio", shell=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=ROOT)
        self.q = queue.Queue(); self.n = 0
        threading.Thread(target=self.reader, daemon=True).start()
    def reader(self):
        f = self.p.stdout
        while True:
            h = b""
            while not h.endswith(b"\r\n\r\n"):
                c = f.read(1)
                if not c: return
                h += c
            n = int([l for l in h.split(b"\r\n") if l.lower().startswith(b"content-length")][0].split(b":")[1]); self.q.put(json.loads(f.read(n)))
    def send(self, o):
        b = json.dumps(o).encode(); self.p.stdin.write(b"Content-Length: %d\r\n\r\n" % len(b) + b); self.p.stdin.flush()
    def req(self, method, params, timeout=120):
        self.n += 1; i = self.n; self.send({"jsonrpc": "2.0", "id": i, "method": method, "params": params}); end = time.time() + timeout
        while time.time() < end:
            try: m = self.q.get(timeout=1)
            except queue.Empty: continue
            if m.get("id") == i: return m.get("result")
    def note(self, method, params): self.send({"jsonrpc": "2.0", "method": method, "params": params})
uri = lambda rel: "file:///" + ROOT + rel
lsp = Lsp(); t0 = time.time()
lsp.req("initialize", {"processId": os.getpid(), "rootUri": "file:///" + ROOT.rstrip("/"), "capabilities": {"textDocument": {"documentSymbol": {"hierarchicalDocumentSymbolSupport": True}}}})
lsp.note("initialized", {}); opened = set()
def open_file(rel):
    if rel not in opened:
        lsp.note("textDocument/didOpen", {"textDocument": {"uri": uri(rel), "languageId": "typescriptreact" if rel.endswith("x") else "typescript", "version": 1, "text": open(ROOT + rel, encoding="utf-8").read()}}); opened.add(rel)
def render(syms, depth, ind=0):
    out = []
    for s in syms:
        r = s["range"]; out.append("%s%s %s %d-%d" % ("  " * ind, KIND.get(s["kind"], str(s["kind"])), s["name"], r["start"]["line"] + 1, r["end"]["line"] + 1))
        if depth > 0 and s.get("children"): out += render(s["children"], depth - 1, ind + 1)
    return out
res = {}
first_lsp = None
for q in Q:
    open_file(q["rel"]); r = {"id": q["id"]}
    t = time.time(); ds = lsp.req("textDocument/documentSymbol", {"textDocument": {"uri": uri(q["rel"])}}); dt = time.time() - t
    if first_lsp is None: first_lsp = dt
    full = open(ROOT + q["rel"], encoding="utf-8").read()
    if q["kind"] in ("overview", "body"):
        outline = "\n".join(render(ds or [], 1)); r["lspOutlineBytes"] = len(outline.encode()); r["lspSeconds"] = round(dt, 2)
        r["lspOutline"] = outline if q["kind"] == "overview" else None
    if q["kind"] == "body":
        body = read_lines(q["rel"], q["s"], q["e"]); r["oracleRangeBytes"] = len(body.encode())
        nm = q["pattern"].split("/")[-1]
        g = subprocess.run(["grep", "-anw", nm, ROOT + q["rel"]], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        r["grepNameBytes"] = len(g.encode()); r["grepNameLines"] = g.count("\n")
    if q["kind"] == "overview":
        g = subprocess.run(["grep", "-anE", "^ {0,4}(export +)?(default +)?(async +)?(function|class|interface|type|enum|const|let|var) +[A-Za-z_]", ROOT + q["rel"]], capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
        g = g.replace(ROOT, ""); r["grepOutlineBytes"] = len(g.encode()); r["grepOutline"] = g
    if q["kind"] == "refs":
        line = open(ROOT + q["rel"], encoding="utf-8").read().split("\n")[q["s"] - 1]; col = line.find(q["path"].split("/")[-1])
        t = time.time(); refs = lsp.req("textDocument/references", {"textDocument": {"uri": uri(q["rel"])}, "position": {"line": q["s"] - 1, "character": max(col, 0)}, "context": {"includeDeclaration": False}}) or []
        r["lspRefSeconds"] = round(time.time() - t, 2)
        rend = "\n".join(sorted("%s:%d" % (x["uri"].replace("file:///" + ROOT, ""), x["range"]["start"]["line"] + 1) for x in refs)); r["lspRefBytes"] = len(rend.encode()); r["lspRefCount"] = len(refs)
        r["lspRefFiles"] = sorted({x["uri"].replace("file:///" + ROOT, "") for x in refs})
        g = subprocess.run(["grep", "-rnaw", q["path"], "src", "webview-ui/src", "--include=*.ts", "--include=*.tsx"], capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=ROOT).stdout
        r["grepRefBytes"] = len(g.encode()); r["grepRefFiles"] = sorted({l.split(":")[0].replace(BS, "/") for l in g.splitlines() if l}); r["grepRefLines"] = g.count("\n")
    r["wholeFileBytes"] = len(full.encode()); r["wholeFileLines"] = full.count("\n") + 1
    res[q["id"]] = r
    print(q["id"], {k: v for k, v in r.items() if k.endswith(("Bytes", "Count", "Lines")) and not isinstance(v, str)}, flush=True)
res["_meta"] = {"lspInitToFirstSymbolSeconds": round(time.time() - t0, 1), "firstDocumentSymbolSeconds": round(first_lsp, 2)}
json.dump(res, open("C:/dev/harness-runs/serena-s0/baselines.json", "w", encoding="utf-8")); lsp.p.kill()
