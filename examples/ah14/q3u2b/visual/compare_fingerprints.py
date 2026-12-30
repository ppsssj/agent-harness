#!/usr/bin/env python3
"""Compares two geometry fingerprints (Before, After). Nodes and routes must be identical at every step. Labels that are not props labels must be identical at every step
where the After run draws no props label; where it does, differences in the other labels are REPORTED (a new label may legitimately move a neighbour) but not failed.
Usage: compare_fingerprints.py before.json after.json [--out report.json]"""
import json
import sys

import re

# ids contain the absolute path of the run's workspace copy, which differs between runs: compare them relative to it
WS = re.compile(r"[A-Za-z]:[\/][^\"]*?[\/]workspace[\/]", re.I)


def load(path):
    return json.loads(WS.sub("<WS>/", open(path, encoding="utf-8").read().replace("\\\\", "/")))


before, after = load(sys.argv[1]), load(sys.argv[2])
report = {"steps": len(before["steps"]), "nodeDiffs": [], "edgeDiffs": [], "labelDiffsWithoutPropsLabels": [], "labelDiffsWithPropsLabels": [], "propsLabelsSeenAt": []}
if [s["name"] for s in before["steps"]] != [s["name"] for s in after["steps"]]:
    report["stepNamesDiffer"] = True
for b, a in zip(before["steps"], after["steps"]):
    if a["propsLabels"]:
        report["propsLabelsSeenAt"].append({"step": a["name"], "zoom": a["zoom"], "lod": a["lod"], "n": a["propsLabels"]})
    if (b["lod"], b["zoom"]) != (a["lod"], a["zoom"]):
        report["nodeDiffs"].append({"step": a["name"], "what": "zoom/lod", "before": [b["lod"], b["zoom"]], "after": [a["lod"], a["zoom"]]})
    if b["nodes"] != a["nodes"]:
        report["nodeDiffs"].append({"step": a["name"], "what": "nodes"})
    if b["edges"] != a["edges"]:
        report["edgeDiffs"].append({"step": a["name"], "what": "edges"})
    if b["labels"] != a["labels"]:
        (report["labelDiffsWithPropsLabels"] if a["propsLabels"] else report["labelDiffsWithoutPropsLabels"]).append({"step": a["name"]})
ok = not report["nodeDiffs"] and not report["edgeDiffs"] and not report["labelDiffsWithoutPropsLabels"] and not report.get("stepNamesDiffer")
report["pass"] = ok
if "--out" in sys.argv:
    json.dump(report, open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8"), indent=1)
print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in report.items()}))
sys.exit(0 if ok else 1)
