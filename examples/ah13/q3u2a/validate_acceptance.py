#!/usr/bin/env python3
"""Validates the hidden acceptance test of AH-13 Q3 unit 2a against deliberate defects in the reference implementation. Calls no AI.

For each defect: write the defective reference into the validation clone, run run_acceptance.py, expect it to FAIL. The clean reference must pass first.
Usage: python validate_acceptance.py --clone DIR --out FILE
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REFERENCE = os.path.join(HERE, "reference", "jsxPropsLabel.ts")

DEFECTS = [
    ("default row limit 4", [("DEFAULT_PROPS_LABEL_LIMIT = 3", "DEFAULT_PROPS_LABEL_LIMIT = 4")]),
    ("row length 25", [("PROPS_LABEL_ROW_CHARS = 24", "PROPS_LABEL_ROW_CHARS = 25")]),
    ("site count ignored in the order", [("b.passedAtSites - a.passedAtSites || ", "")]),
    ("locale order for ties", [("b.passedAtSites - a.passedAtSites || byCodeUnits(a.name, b.name)", "b.passedAtSites - a.passedAtSites || a.name.localeCompare(b.name)")]),
    ("React key shown as a prop", [('p.delivered !== "no"', "true")]),
    ("more wording capitalised", [("`+${moreCount} more`", "`+${moreCount} More`")]),
    ("more count is every prop", [("Math.max(ordered.length - rows.length, 0)", "ordered.length")]),
    ("variants off by one", [("entry.values.length - 1, 0", "entry.values.length, 0")]),
    ("cut by UTF-16 units", [("const chars = Array.from(text);", 'const chars = text.split("");')]),
    ("cut boundary off by one", [("if (chars.length <= max) {", "if (chars.length < max) {")]),
    ("no ellipsis", [('chars.slice(0, max - 1).join("") + "…"', 'chars.slice(0, max).join("")')]),
    ("invalid limit accepted", [("Number.isInteger(limit) && limit >= 0 ? limit :", "limit >= 0 ? limit :")]),
    ("unknown spread never flagged", [("unknownSpread: !projection.complete", "unknownSpread: false")]),
    ("children flag from the site count", [("projection.childrenSites > 0", "projection.siteCount > 0")]),
    ("input projection mutated", [('const received = projection.props.filter((p) => p.delivered !== "no");', 'const received = projection.props.filter((p) => p.delivered !== "no"); projection.props.reverse();')]),
    ("full text is the cut text", [("fullText, truncated: shown.truncated", "fullText: shown.text, truncated: shown.truncated")]),
    ("least common value shown", [("const first = entry.values[0];", "const first = entry.values[entry.values.length - 1];")]),
    ("+0 more shown", [("moreCount > 0 ? `+${moreCount} more` : null", "`+${moreCount} more`")]),
    ("limit zero means default", [("Number.isInteger(limit) && limit >= 0", "Number.isInteger(limit) && limit > 0")]),
    ("empty value text invented", [('first ? first.display : "(value text not recorded)"', 'first ? first.display : ""')]),
]


def run(clone, out):
    cmd = [sys.executable, os.path.join(HERE, "run_acceptance.py"), "--clone", clone, "--out", out, "--expected", "15"]
    done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.returncode == 0, json.load(open(out, encoding="utf-8"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clone", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    target = os.path.join(args.clone, "src", "shared", "jsxPropsLabel.ts")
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
