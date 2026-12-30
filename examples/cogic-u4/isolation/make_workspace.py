#!/usr/bin/env python3
"""Builds one isolated, history-free workspace of the frozen U4 start commit for ONE experiment condition.

  python make_workspace.py --tar C:/dev/isolated/u4-baseline/start-9fb4071.tar --out C:/dev/isolated/u4-runs/<condition>/workspace [--node-modules-from DIR] [--make-manifest BASELINE.json]

What it guarantees
- the files are exactly the start commit's (every file is checked against BASELINE.json: SHA-256 per file, none missing, none extra);
- no git history of the product: the workspace gets a fresh repository with ONE commit, so no later commit, branch, PR or reference can be reached from it;
- nothing of the harness repository, the hidden acceptance test, the private reference or another condition is copied into it.
It does not start any agent and makes no AI call.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))


def sha256(b):
    return hashlib.sha256(b).hexdigest()


def manifest_of(tar_path):
    out = {}
    with tarfile.open(tar_path) as t:
        for m in t:
            if m.isfile():
                out[m.name] = sha256(t.extractfile(m).read())
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tar", required=True)
    ap.add_argument("--out")
    ap.add_argument("--node-modules-from", help="copy (not link) the installed node_modules of the product from here: root and webview-ui")
    ap.add_argument("--make-manifest", help="write BASELINE.json from the tar and stop (done once, at freeze time)")
    a = ap.parse_args()
    tar_sha = sha256(open(a.tar, "rb").read())
    if a.make_manifest:
        data = {"tar_sha256": tar_sha, "start_commit": "9fb407170f073dfcafd86b869f8bb9757790e080", "start_tree": "07e3b85c903870e354223f6e452d09b71e7910f9", "files_sha256": manifest_of(a.tar)}
        json.dump(data, open(a.make_manifest, "w"), indent=0)
        print("manifest", len(data["files_sha256"]), "files, tar", tar_sha[:12])
        return 0
    base = json.load(open(os.path.join(HERE, "BASELINE.json")))
    if tar_sha != base["tar_sha256"]:
        print("REFUSED: the tar is not the frozen start commit", file=sys.stderr)
        return 2
    out = os.path.abspath(a.out)
    if os.path.exists(out) and os.listdir(out):
        print("REFUSED: output folder is not empty", file=sys.stderr)
        return 2
    os.makedirs(out, exist_ok=True)
    with tarfile.open(a.tar) as t:
        t.extractall(out)
    # exactness: every file equal to the manifest, none missing, none extra
    want = base["files_sha256"]
    got = {}
    for d, _, fs in os.walk(out):
        for n in fs:
            p = os.path.join(d, n)
            got[os.path.relpath(p, out).replace(os.sep, "/")] = sha256(open(p, "rb").read())
    missing = sorted(set(want) - set(got))
    extra = sorted(set(got) - set(want))
    changed = sorted(k for k in want if k in got and want[k] != got[k])
    if missing or extra or changed:
        print("REFUSED: workspace differs from the start commit", missing[:3], extra[:3], changed[:3], file=sys.stderr)
        return 3
    env = dict(os.environ, GIT_AUTHOR_NAME="u4-baseline", GIT_AUTHOR_EMAIL="u4@example.invalid", GIT_COMMITTER_NAME="u4-baseline", GIT_COMMITTER_EMAIL="u4@example.invalid")
    for cmd in (["git", "init", "-q"], ["git", "config", "core.autocrlf", "false"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "U4 start (content of Cogic 9fb4071; no history)"]):
        subprocess.run(cmd, cwd=out, check=True, env=env)
    n = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=out, capture_output=True, text=True).stdout.strip()
    if a.node_modules_from:
        for rel in ("node_modules", os.path.join("webview-ui", "node_modules")):
            src = os.path.join(a.node_modules_from, rel)
            if os.path.isdir(src):
                subprocess.run(["robocopy", src, os.path.join(out, rel), "/MIR", "/MT:8", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"], capture_output=True)
    print(json.dumps({"workspace": out, "files_verified": len(want), "commits_in_history": int(n), "node_modules_copied": bool(a.node_modules_from)}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
