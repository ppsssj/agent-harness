#!/usr/bin/env python3
"""Aggregates the alternating Before/After runs of frames2.mjs against the limits recorded BEFORE measuring (docs/AH_14_Q3_U2B_PLAN.md): median After <= Before + 10 %, p95 After <= Before + 15 %,
no frame over 50 ms in After that Before did not also have. The rAF figures are clamped by the 60 Hz vertical sync of this PC, so the scene's own figures and the long tasks are reported next to them.
Usage: frame_report.py DIR [--out report.json]"""
import glob
import json
import os
import statistics
import sys

d = sys.argv[1]
runs = {s: [json.load(open(p, encoding="utf-8")) for p in sorted(glob.glob(os.path.join(d, s + "-*.json"))) if "guard" not in p] for s in ("before", "after")}
KEYS = ("rafMedianMs", "rafP95Ms", "rafMaxMs", "rafOver50", "longTasks", "longTaskMaxMs", "sceneLastFrameMedianMs", "sceneLastFrameMaxMs", "sceneBuildLabelsMaxMs", "sceneBuildEdgesMaxMs", "sceneDrawCallsMedian", "frames", "propsLabelsAtEnd")
rep = {"limits": {"medianPct": 10, "p95Pct": 15, "newOver50": 0}, "runs": {k: len(v) for k, v in runs.items()}}
for side, rs in runs.items():
    rep[side] = {k: [r.get(k) for r in rs] for k in KEYS}
    rep[side]["mean"] = {k: round(statistics.mean(v for v in rep[side][k] if v is not None), 3) for k in KEYS if any(v is not None for v in rep[side][k])}
b, a = rep["before"]["mean"], rep["after"]["mean"]
pct = lambda x, y: round(100 * (y - x) / x, 2) if x else None
rep["rafMedianChangePct"] = pct(b["rafMedianMs"], a["rafMedianMs"])
rep["rafP95ChangePct"] = pct(b["rafP95Ms"], a["rafP95Ms"])
rep["newOver50"] = max(0, max(rep["after"]["rafOver50"]) - max(rep["before"]["rafOver50"]))
rep["sceneFrameMedianChangePct"] = pct(b.get("sceneLastFrameMedianMs"), a.get("sceneLastFrameMedianMs"))
rep["afterHadPropsLabels"] = all((n or 0) > 0 for n in rep["after"]["propsLabelsAtEnd"])
rep["beforeHadNoPropsLabels"] = all((n or 0) == 0 for n in rep["before"]["propsLabelsAtEnd"])
rep["withinLimits"] = bool(rep["rafMedianChangePct"] <= 10 and rep["rafP95ChangePct"] <= 15 and rep["newOver50"] == 0)
if "--out" in sys.argv:
    json.dump(rep, open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8"), indent=1)
print(json.dumps({k: v for k, v in rep.items() if k not in ("before", "after")}))
for side in ("before", "after"):
    print(side.ljust(6), {k: rep[side][k] for k in ("rafMedianMs", "rafP95Ms", "rafMaxMs", "longTasks", "sceneLastFrameMedianMs", "sceneLastFrameMaxMs", "sceneBuildLabelsMaxMs", "sceneBuildEdgesMaxMs", "propsLabelsAtEnd")})
