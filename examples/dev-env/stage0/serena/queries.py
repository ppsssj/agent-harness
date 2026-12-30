import json, os, re, subprocess
B = "C:/dev/harness-runs/serena-s0"; ROOT = B + "/cogic/"
truth = json.load(open(B + "/truth.json", encoding="utf-8"))
CP, SC, AP, AN, IN, PN, OR = ("webview-ui/src/components/CanvasPane.tsx", "webview-ui/src/webgl/scene.ts", "webview-ui/src/App.tsx", "src/analyzer/analyze.ts",
                              "webview-ui/src/components/Inspector.tsx", "src/panel/CodeGraphPanel.ts", "src/shared/obstacleRoute.ts")
def sym(rel, path): return next(s for s in truth[rel]["symbols"] if s["path"] == path)
def closest_top(rel, target, kinds=("function",)):
    c = [s for s in truth[rel]["symbols"] if "/" not in s["path"] and s["kind"] in kinds]
    return min(c, key=lambda s: abs(s["bytes"] - target))["path"]
def files_mentioning(name, own):
    n = 0
    for base in ("src", "webview-ui/src"):
        for d, _, fs in os.walk(ROOT + base):
            if "node_modules" in d: continue
            for f in fs:
                if f.endswith((".ts", ".tsx")) and os.path.join(d, f).replace("\\", "/") != (ROOT + own):
                    try:
                        if re.search(r"\b%s\b" % re.escape(name), open(os.path.join(d, f), encoding="utf-8", errors="replace").read()): n += 1
                    except OSError: pass
    return n
def ref_pick():
    for s in truth[OR]["symbols"]:
        if "/" not in s["path"] and s["kind"] in ("function", "class") and 2 <= files_mentioning(s["path"], OR) <= 8 and s["bytes"] > 400: return s["path"]
def build():
    Q = []
    for rel, short in ((CP, "CanvasPane"), (SC, "scene"), (AP, "App"), (AN, "analyze"), (IN, "Inspector")):
        Q.append(dict(id="overview:" + short, kind="overview", rel=rel, depth=1))
    for rel, path in ((OR, "CrossingGrid"), (AN, closest_top(AN, 4000)), (IN, closest_top(IN, 5000)), (CP, "CanvasPane")):
        Q.append(dict(id="top:" + path, kind="body", rel=rel, path=path, level="top"))
    for rel, path, pat in ((CP, "CanvasPane/snapshot", "snapshot"), (CP, "toReactFlowNodes/appendCodeNodesForFileGroup", "toReactFlowNodes/appendCodeNodesForFileGroup"), (SC, "GraphScene/rebuildEdges", "GraphScene/rebuildEdges"),
                           (AP, "App/onMessage", "onMessage"), (AN, "buildActiveFileGraph/walk", "buildActiveFileGraph/walk"), (IN, "InspectorCore/sectionNodes", "InspectorCore/sectionNodes"),
                           (PN, "CodeGraphPanel/init", "CodeGraphPanel/init")):
        Q.append(dict(id="nested:" + path, kind="body", rel=rel, path=path, pattern=pat, level="nested"))
    for rel, path in ((SC, "GraphScene"), (AN, "buildActiveFileGraph"), (PN, "CodeGraphPanel"), (OR, ref_pick())):
        Q.append(dict(id="refs:" + path, kind="refs", rel=rel, path=path))
    for q in Q:
        q.setdefault("pattern", q.get("path"))
        if q["kind"] == "body" or q["kind"] == "refs":
            s = sym(q["rel"], q["path"]); q["s"], q["e"], q["bytes"] = s["s"], s["e"], s["bytes"]
    return Q
if __name__ == "__main__":
    for q in build(): print(q)
