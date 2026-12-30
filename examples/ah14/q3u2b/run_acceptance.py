#!/usr/bin/env python3
"""Independent acceptance run for AH-14 Q3 unit 2b. Calls no AI.

Copies the hidden test into the clone, compiles the clone with tsc into a directory OUTSIDE the clone, runs only that compiled test with mocha (tdd, json
reporter), removes the copy, and checks the clone tree is byte-identical before and after. Usage: python run_acceptance.py --clone DIR --out FILE [--expected 15]
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "zzAcceptanceQ3U2b.test"


def tree_digest(root):
    out = subprocess.run(["git", "-C", root, "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True).stdout
    h = hashlib.sha256(out.encode())
    for line in sorted(out.splitlines()):
        rel = line[3:].strip().strip('"')
        full = os.path.join(root, *rel.split("/"))
        if os.path.isfile(full):
            with open(full, "rb") as fh:
                h.update(rel.encode() + hashlib.sha256(fh.read()).digest())
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clone", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--expected", type=int, default=19)
    args = ap.parse_args()
    clone = os.path.abspath(args.clone)
    npx = "npx.cmd" if os.name == "nt" else "npx"
    before = tree_digest(clone)
    target = os.path.join(clone, "src", "test", NAME + ".ts")
    shutil.copyfile(os.path.join(HERE, "acceptance.test.ts"), target)
    build = tempfile.mkdtemp(prefix="q3u2b-build-")
    report = {"expectedTests": args.expected}
    try:
        comp = subprocess.run([npx, "tsc", "-p", "./", "--outDir", build], cwd=clone, capture_output=True, text=True, encoding="utf-8", errors="replace")
        report["compile"] = {"exitCode": comp.returncode, "errors": (comp.stdout + comp.stderr).strip().splitlines()[:8]}
        if comp.returncode == 0:
            js = os.path.join(build, "test", NAME + ".js")
            run = subprocess.run([npx, "mocha", "--ui", "tdd", "--reporter", "json", js], cwd=clone, capture_output=True, text=True, encoding="utf-8", errors="replace")
            text = run.stdout
            data = json.loads(text[text.index("{"):text.rindex("}") + 1]) if "{" in text else {}
            st = data.get("stats", {})
            report["mocha"] = {"exitCode": run.returncode, "tests": st.get("tests"), "passes": st.get("passes"), "failures": st.get("failures"),
                               "failed": [f.get("fullTitle") for f in data.get("failures", [])][:12]}
    finally:
        if os.path.exists(target):
            os.remove(target)
        shutil.rmtree(build, ignore_errors=True)
    after = tree_digest(clone)
    report["treeUnchanged"] = before == after
    m = report.get("mocha") or {}
    report["pass"] = bool(report["compile"]["exitCode"] == 0 and m.get("exitCode") == 0 and m.get("tests") == args.expected and m.get("failures") == 0 and report["treeUnchanged"])
    with open(args.out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("compile", "mocha", "treeUnchanged", "pass") if k in report}, indent=1)[:900])
    return 0 if report["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
