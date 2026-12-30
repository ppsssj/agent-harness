#!/usr/bin/env python3
"""AH-16: do the v2 regression tests reject deliberate defects of the module? Works in an isolated clone (default cogic-ah14-ref), never in the product clone. Calls no AI.
Usage: validate_tests.py --clone DIR --out FILE"""
import argparse, json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, "module-under-test.ts")
TEST = os.path.join(HERE, "regression.test.ts")
D = [
    ("single site still announced", [('if (label.siteCount > 1) {footer.push(`${label.siteCount} sites`);}', 'footer.push(`${label.siteCount} sites`);')]),
    ("sites never counted", [('if (label.siteCount > 1) {footer.push(`${label.siteCount} sites`);}', '')]),
    ("many values shown as one value", [('row.variants > 0 ? cutRow(`${row.name}: ${row.variants + 1} values`, PROPS_LABEL_ROW_CHARS) : row.text', 'row.text')]),
    ("values count off by one", [('${row.variants + 1} values', '${row.variants} values')]),
    ("hidden props not counted", [('if (label.moreCount > 0) {footer.push(', 'if (false) {footer.push(')]),
    ("hidden prop plural always", [('label.moreCount === 1 ? "prop" : "props"', '"props"')]),
    ("spread mark missing", [('if (label.unknownSpread) {footer.push("+ spread");}', '')]),
    ("spread mark wording", [('"+ spread"', '"+ spread (unknown props)"')]),
    ("footer separator", [('footer.join(" · ")', 'footer.join(", ")')]),
    ("footer before the rows", [('const lines: PropsEdgeLabelLine[] = [];\n  let otherValues = 0;', 'const lines: PropsEdgeLabelLine[] = [{ kind: "footer", text: "" }];\n  let otherValues = 0;')]),
    ("other values not summed", [('otherValues += row.variants;', 'otherValues = row.variants;')]),
    ("many-valued row not cut", [('cutRow(`${row.name}: ${row.variants + 1} values`, PROPS_LABEL_ROW_CHARS)', '`${row.name}: ${row.variants + 1} values`')]),
    ("aggregated edge gets a label", [('edge.isDataflow || edge.aggregated || edge.memberIds.length !== 1', 'edge.isDataflow || edge.memberIds.length !== 1')]),
    ("several members get a label", [('edge.isDataflow || edge.aggregated || edge.memberIds.length !== 1', 'edge.isDataflow || edge.aggregated || edge.memberIds.length < 1')]),
    ("dataflow edge gets a label", [('edge.isDataflow || edge.aggregated', 'edge.aggregated')]),
    ("visible while exporting", [('if (!policyOn || exporting || layer !== "symbol")', 'if (!policyOn || layer !== "symbol")')]),
    ("visible at the File layer", [('layer !== "symbol"', 'layer !== "symbol" && layer !== "file"')]),
    ("size rule strict", [('return nominalPx * zoom >= targetPx;', 'return nominalPx * zoom > targetPx;')]),
    ("font size fallback ignored", [('return Number.isFinite(px) && px > 0 ? px : fallback;', 'return px;')]),
    ("null for a spread-only label", [('label.rows.length === 0 && label.moreCount === 0 && !label.unknownSpread', 'label.rows.length === 0')]),
    ("limit not passed on", [('propsLabelFrom(projectJsxProps(sites), limit)', 'propsLabelFrom(projectJsxProps(sites))')]),
]

def run(clone):
    out = tempfile.mkdtemp(prefix="ah16v-")
    try:
        c = subprocess.run(["npx.cmd" if os.name == "nt" else "npx", "tsc", "-p", "./", "--outDir", out], cwd=clone, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if c.returncode != 0:
            return "COMPILE_ERROR", c.stdout[:200]
        m = subprocess.run(["npx.cmd" if os.name == "nt" else "npx", "mocha", "--ui", "tdd", os.path.join(out, "test", "jsxPropsEdgeLabel.test.js")], cwd=clone, capture_output=True, text=True, encoding="utf-8", errors="replace")
        return ("PASS" if m.returncode == 0 else "FAIL"), (m.stdout.count("failing") and [l for l in m.stdout.splitlines() if "failing" in l][:1])
    finally:
        shutil.rmtree(out, ignore_errors=True)

ap = argparse.ArgumentParser(); ap.add_argument("--clone", required=True); ap.add_argument("--out", required=True); a = ap.parse_args()
mod_target = os.path.join(a.clone, "src", "shared", "jsxPropsEdgeLabel.ts"); test_target = os.path.join(a.clone, "src", "test", "jsxPropsEdgeLabel.test.ts")
clean = open(MODULE, encoding="utf-8", newline="").read().replace("\r\n", "\n")
shutil.copyfile(TEST, test_target)
report = {"defects": []}
try:
    open(mod_target, "w", encoding="utf-8", newline="").write(clean)
    report["cleanPasses"] = run(a.clone)[0] == "PASS"
    for name, edits in D:
        text = clean
        for old, new in edits:
            if text.count(old) != 1:
                report["defects"].append({"name": name, "result": "PATTERN_NOT_UNIQUE", "count": text.count(old)}); break
            text = text.replace(old, new)
        else:
            open(mod_target, "w", encoding="utf-8", newline="").write(text)
            r, _ = run(a.clone)
            report["defects"].append({"name": name, "result": "KILLED" if r in ("FAIL", "COMPILE_ERROR") else "SURVIVED", "by": r})
            print(("killed   " if r in ("FAIL", "COMPILE_ERROR") else "SURVIVED ") + name, flush=True)
finally:
    open(mod_target, "w", encoding="utf-8", newline="").write(clean)
report["killed"] = sum(1 for d in report["defects"] if d["result"] == "KILLED"); report["total"] = len(D)
json.dump(report, open(a.out, "w", encoding="utf-8"), indent=1)
print("clean passes:", report["cleanPasses"], "| killed", report["killed"], "of", report["total"])
