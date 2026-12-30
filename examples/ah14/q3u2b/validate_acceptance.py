#!/usr/bin/env python3
"""Validates the hidden acceptance test of AH-14 Q3 unit 2b against deliberate defects in the reference implementation. Calls no AI.

For each defect: write the defective reference into the validation clone, run run_acceptance.py, expect it to FAIL. The clean reference must pass first.
Usage: python validate_acceptance.py --clone DIR --out FILE
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REFERENCE = os.path.join(HERE, "reference", "jsxPropsEdgeLabel.ts")

DEFECTS = [
    ("site line always plural", [('label.siteCount === 1 ? "1 site" : `${label.siteCount} sites`', '`${label.siteCount} sites`')]),
    ("site line missing", [('const lines: PropsEdgeLabelLine[] = [{ kind: "sites", text: label.siteCount === 1 ? "1 site" : `${label.siteCount} sites` }];', "const lines: PropsEdgeLabelLine[] = [];")]),
    ("other values marker missing", [("const marker = row.variants > 0 ?", "const marker = false ?")]),
    ("marker wording", [("(+${row.variants} ${row.variants === 1", "(${row.variants} more ${row.variants === 1")]),
    ("marker always plural", [('row.variants === 1 ? "value" : "values"', '"values"')]),
    ("marker cut with the row", [('lines.push({ kind: "prop", text: row.text + marker });', 'lines.push({ kind: "prop", text: (row.text + marker).slice(0, 24) });')]),
    ("hidden props wording", [("`+${label.moreCount} more ${label.moreCount === 1", "`+${label.moreCount} further ${label.moreCount === 1")]),
    ("hidden props always plural", [('label.moreCount === 1 ? "prop" : "props"', '"props"')]),
    ("hidden props line missing", [("if (label.moreCount > 0) {", "if (false) {")]),
    ("unknown spread line missing", [("if (label.unknownSpread) {", "if (false) {")]),
    ("spread line text", [('"+ spread (unknown props)"', '"+ spread"')]),
    ("spread line has the wrong kind", [('kind: "spread", text:', 'kind: "more", text:')]),
    ("other values not summed", [("otherValues += row.variants;", "otherValues = row.variants;")]),
    ("hidden props reported as other values", [("hiddenProps: label.moreCount, otherValues }", "hiddenProps: otherValues, otherValues: label.moreCount }")]),
    ("null for a spread-only label", [("label.rows.length === 0 && label.moreCount === 0 && !label.unknownSpread", "label.rows.length === 0")]),
    ("limit not passed on", [("propsLabelFrom(projectJsxProps(sites), limit)", "propsLabelFrom(projectJsxProps(sites))")]),
    ("children drawn as a line", [("return { lines, siteCount", 'return { lines: label.hasChildren ? [...lines, { kind: "more" as const, text: "children" }] : lines, siteCount')]),
    ("visible at the File layer", [('layer !== "symbol"', 'layer !== "symbol" && layer !== "file"')]),
    ("visible at the Detail layer", [('layer !== "symbol"', 'layer !== "symbol" && layer !== "detail"')]),
    ("visible without a policy", [("if (!policyOn || exporting || layer", "if (exporting || layer")]),
    ("visible while exporting", [("if (!policyOn || exporting || layer", "if (!policyOn || layer")]),
    ("size rule strict", [("return nominalPx * zoom >= targetPx;", "return nominalPx * zoom > targetPx;")]),
    ("invalid numbers accepted", [("if (![zoom, nominalPx, targetPx].every((v) => Number.isFinite(v) && v > 0)) {", "if (false) {")]),
    ("font size: last number instead of the first", [("const m = /(?:^|\s)(\d+(?:\.\d+)?)px(?=$|[\s/])/.exec(font);", "const m = /(\d+)px(?!.*px)/.exec(font);")]),
    ("font size: fallback ignored", [("return Number.isFinite(px) && px > 0 ? px : fallback;", "return Number.isFinite(px) ? px : 0;")]),
]


def run(clone, out):
    cmd = [sys.executable, os.path.join(HERE, "run_acceptance.py"), "--clone", clone, "--out", out, "--expected", "19"]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.returncode == 0, json.load(open(out, encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clone", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    target = os.path.join(args.clone, "src", "shared", "jsxPropsEdgeLabel.ts")
    with open(REFERENCE, encoding="utf-8", newline="") as handle:
        clean = handle.read()
    report = {"cleanPasses": None, "defects": []}
    scratch = args.out + ".run.json"
    try:
        with open(target, "w", encoding="utf-8", newline="") as handle:
            handle.write(clean)
        report["cleanPasses"], _ = run(args.clone, scratch)
        for name, edits in DEFECTS:
            text = clean
            for old, new in edits:
                if text.count(old) != 1:
                    report["defects"].append({"name": name, "result": "PATTERN_NOT_UNIQUE", "count": text.count(old)})
                    break
                text = text.replace(old, new)
            else:
                with open(target, "w", encoding="utf-8", newline="") as handle:
                    handle.write(text)
                passed, data = run(args.clone, scratch)
                failed = (data.get("mocha") or {}).get("failed") or []
                report["defects"].append({"name": name, "result": "SURVIVED" if passed else "KILLED", "firstFailedTests": [f.split(" ", 4)[-1][:70] for f in failed[:2]],
                                          "compileExit": data["compile"]["exitCode"]})
                print(("SURVIVED " if passed else "killed   ") + name, flush=True)
    finally:
        with open(target, "w", encoding="utf-8", newline="") as handle:
            handle.write(clean)
    report["killed"] = sum(1 for d in report["defects"] if d["result"] == "KILLED")
    report["total"] = len(DEFECTS)
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    print("clean reference passes:", report["cleanPasses"], "| killed", report["killed"], "of", report["total"])
    return 0 if report["cleanPasses"] and all(d["result"] == "KILLED" for d in report["defects"]) else 1


if __name__ == "__main__":
    sys.exit(main())
