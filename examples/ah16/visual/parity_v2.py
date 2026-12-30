#!/usr/bin/env python3
"""Graph label against Inspector, label design of AH-16, for every JSX relation seen in the Inspector (App's and Toolbar's).
Per relation: the sites line ("N sites" only when N > 1), every drawn row ("name=value" with the written value, or "name: N values" with N distinct values), the hidden-props count and the spread mark.
Usage: parity_v2.py LABELS_LOG INSPECTOR_LOG... [--out parity.json]   (the logs of ui_states_v2.mjs; labels come from labelsAtZoom, relations from inspector and inspectorToolbar)"""
import json
import re
import sys

args = [a for a in sys.argv[1:] if not a.startswith("--")]
out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
if out:
    args = [a for a in args if a != out]
labels_log = json.load(open(args[0], encoding="utf-8"))
blocks = []
for p in args[1:]:
    d = json.load(open(p, encoding="utf-8"))
    blocks += d.get("inspector", []) + d.get("inspectorToolbar", [])
key = lambda eid: re.sub(r"^.*?(\w+\.tsx):\d+->.*?(\w+\.tsx):\d+.*$", r"\1->\2", str(eid))
labels = {key(l["edgeId"]): l["propsLines"] for l in labels_log["labelsAtZoom"]}
LINE = re.compile(r"^(?P<name>[^\s=({][^\s=(]*)(?: = (?P<value>.*?))? \((?P<kind>[a-z-]+)\)")
seen, results, ok = set(), [], True
for blk in blocks:
    k = key(blk["edgeId"])
    if k in seen:
        continue
    seen.add(k)
    props, spreads = {}, 0
    for site in blk["sites"]:
        for ln in site:
            ln = ln.strip()
            if ln.startswith("{...") or "...)" in ln[:6]:
                spreads += 1; continue
            if ln.startswith("children"):
                continue
            m = LINE.match(ln)
            if m:
                props.setdefault(m["name"], []).append(m["value"] if m["value"] is not None else "true")
    lines = labels.get(k)
    r = {"relation": k, "inspectorSites": len(blk["sites"]), "inspectorProps": {n: len(set(v)) for n, v in props.items()}, "inspectorSpreads": spreads, "label": lines}
    if lines is None:
        r.update({"pass": False, "issues": ["no label"]}); results.append(r); ok = False; continue
    issues = []
    n_sites = len(blk["sites"])
    footer = next((l for l in lines if re.match(r"^(\d+ sites|\+\d+ more props?|\+ spread)", l)), None)
    parts = footer.split(" · ") if footer else []
    sites_part = next((p for p in parts if re.match(r"^\d+ sites$", p)), None)
    if (n_sites > 1) != bool(sites_part) or (sites_part and int(sites_part.split()[0]) != n_sites):
        issues.append(f"sites: label {sites_part!r}, Inspector {n_sites}")
    rows = [l for l in lines if l is not footer]
    for row in rows:
        m = re.match(r"^(?P<name>[^:=]+): (?P<n>\d+) values$", row)
        if m:
            distinct = len(set(props.get(m["name"], [])))
            if distinct != int(m["n"]):
                issues.append(f"{m['name']}: label says {m['n']} values, Inspector has {distinct}")
            continue
        m = re.match(r"^(?P<name>[^=]+)=(?P<val>.*)$", row)
        if not m:
            issues.append(f"unreadable row {row!r}"); continue
        vals = props.get(m["name"], [])
        written = [v.strip('"') for v in vals]
        plain = m["val"].strip("{}").strip('"')
        if len(set(vals)) != 1 or (plain not in written and not (m["val"] == "true" and "true" in vals) and not m["val"].endswith("…")):
            issues.append(f"{m['name']}: shown {m['val']!r} but Inspector has {sorted(set(vals))}")
    more = next((p for p in parts if re.match(r"^\+\d+ more props?$", p)), None)
    hidden_expected = len(props) - len(rows)
    hidden_got = int(re.match(r"^\+(\d+)", more)[1]) if more else 0
    if hidden_expected != hidden_got:
        issues.append(f"hidden props: label {hidden_got}, Inspector {hidden_expected}")
    if (spreads > 0) != ("+ spread" in parts):
        issues.append(f"spread: label {'+ spread' in parts}, Inspector {spreads}")
    r.update({"pass": not issues, "issues": issues}); ok = ok and not issues; results.append(r)
res = {"pass": ok, "relations": results}
if out:
    json.dump(res, open(out, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for r in results:
    print(("PASS " if r["pass"] else "FAIL ") + r["relation"], r["issues"] or "", r["label"])
print("parity", "PASS" if ok else "FAIL", f"({len(results)} relations)")
