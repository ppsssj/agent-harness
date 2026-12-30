#!/usr/bin/env python3
"""Graph label against Inspector: for every JSX relation of App, the label's site count, drawn rows, other-value markers and hidden-props line must agree with the Inspector's per-site lists.
Usage: parity.py AFTER_LOG_WITH_LABELS.json AFTER_INSPECTOR_LOG.json [--out parity.json]"""
import json
import re
import sys

labels_log = json.load(open(sys.argv[1], encoding="utf-8"))
insp_log = json.load(open(sys.argv[2], encoding="utf-8"))
key = lambda eid: re.sub(r"^.*?(\w+\.tsx):\d+->.*?(\w+\.tsx):\d+.*$", r"\1->\2", str(eid))
labels = {key(l["edgeId"]): l["propsLines"] for l in labels_log["labelsAtZoom"]}
LINE = re.compile(r"^(?P<name>[^\s=(]+)(?: = (?P<value>.*?))? \((?P<kind>[a-z-]+)\)")
result, ok = [], True
for blk in insp_log["inspector"]:
    k = key(blk["edgeId"])
    props = {}  # name -> list of values (one per site that passes it)
    for site in blk["sites"]:
        for ln in site:
            m = LINE.match(ln.strip())
            if not m or ln.startswith("children"):
                continue
            props.setdefault(m["name"], []).append(m["value"] if m["value"] is not None else "true")
    lines = labels.get(k)
    check = {"relation": k, "inspectorSites": len(blk["sites"]), "label": lines}
    if lines is None:
        check["pass"] = False; check["why"] = "no label"; result.append(check); ok = False; continue
    sites_ok = lines[0] == ("1 site" if len(blk["sites"]) == 1 else f"{len(blk['sites'])} sites")
    rows = [l for l in lines[1:] if not l.startswith("+") ]
    more = next((l for l in lines if re.match(r"^\+\d+ more props?$", l)), None)
    spread = any(l.startswith("+ spread") for l in lines)
    row_ok, why = True, []
    for r in rows:
        m = re.match(r"^(?P<name>[^=]+)=(?P<val>.*?)(?: \(\+(?P<n>\d+) values?\))?$", r)
        name, shown = m["name"], m["val"]
        vals = props.get(name, [])
        distinct = len(set(vals))
        expected_other = distinct - 1
        got_other = int(m["n"] or 0)
        # the shown text is the written value (the label wraps identifiers and expressions in braces, the Inspector does not)
        written = [v.strip('"') for v in vals]
        plain = shown.strip("{}").strip('"')
        if plain not in written and not (shown == "true" and "true" in vals):
            row_ok = False; why.append(f"{name}: shown {shown!r} not among {vals}")
        if got_other != expected_other:
            row_ok = False; why.append(f"{name}: marker {got_other} but Inspector has {distinct} distinct values")
    hidden_expected = len(props) - len(rows)
    hidden_got = int(re.match(r"^\+(\d+)", more)[1]) if more else 0
    if hidden_expected != hidden_got:
        row_ok = False; why.append(f"hidden props: label {hidden_got}, Inspector {hidden_expected}")
    check.update({"sitesAgree": sites_ok, "rowsAgree": row_ok, "issues": why, "spreadLine": spread, "pass": bool(sites_ok and row_ok)})
    ok = ok and check["pass"]
    result.append(check)
out = {"pass": ok, "relations": result}
if "--out" in sys.argv:
    json.dump(out, open(sys.argv[sys.argv.index("--out") + 1], "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for r in result:
    print(("PASS " if r["pass"] else "FAIL ") + r["relation"], r.get("issues") or "", r["label"])
print("parity", "PASS" if ok else "FAIL")
