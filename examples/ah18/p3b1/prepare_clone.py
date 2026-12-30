#!/usr/bin/env python3
"""A history-clean clone at the start commit: no remote, no branch, tag or reflog beyond the commit, no object newer than it. Optionally `npm ci`.

Usage: prepare_clone.py SRC_REPO SHA DEST [--npm-ci]     Calls no AI. Exit 0 only if the clone holds nothing that is not an ancestor of SHA.
"""
import subprocess
import sys


def git(dest, *args):
    return subprocess.run(["git", "-C", dest] + list(args), capture_output=True, text=True, encoding="utf-8", errors="replace", check=True).stdout


def prepare(src, sha, dest):
    subprocess.run(["git", "clone", "-q", "--no-local", "--no-hardlinks", src, dest], check=True)
    git(dest, "checkout", "-q", "--detach", sha)
    for branch in git(dest, "for-each-ref", "--format=%(refname)").split():
        git(dest, "update-ref", "-d", branch)
    for remote in git(dest, "remote").split():
        git(dest, "remote", "remove", remote)
    git(dest, "reflog", "expire", "--expire=now", "--all")
    git(dest, "gc", "-q", "--prune=now")
    head = git(dest, "rev-parse", "HEAD").strip()
    extra = git(dest, "rev-list", "--all", "--not", head).split()
    unreachable = git(dest, "count-objects", "-v")
    return {"head": head, "refsBeyondStart": extra, "ok": head == sha and not extra, "remotes": git(dest, "remote").split(), "countObjects": unreachable.split("\n")[:3]}


def main(argv=None):
    argv = list(argv if argv is not None else sys.argv[1:])
    npm = "--npm-ci" in argv
    argv = [x for x in argv if x != "--npm-ci"]
    result = prepare(argv[0], argv[1], argv[2])
    if npm and result["ok"]:
        done = subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=argv[2], shell=(sys.platform == "win32"))
        result["npmCi"] = done.returncode
    print(result)
    return 0 if result["ok"] and result.get("npmCi", 0) == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
