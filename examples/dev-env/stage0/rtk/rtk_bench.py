import json, os, re, subprocess, sys, time
R = "C:/dev/harness-runs/rtk-s0"; PEE = "C:/dev/harness-runs/xreview-pr86"; COG = "C:/dev/harness-runs/serena-s0/cogic"
BASE = "611d9697cee82411f79e3ca56754830eec9cd507"
ENV = dict(os.environ, RTK_DB_PATH=R + "/state/tracking.db", RTK_RECALL_DB=R + "/state/recall.db", RTK_CONFIG_DIR=R + "/state/config", DO_NOT_TRACK="1",
           CLAUDECODE="1", AI_AGENT="claude-code", NO_COLOR="1", PATH=R + "/bin;" + os.environ["PATH"])
RTK = R + "/bin/rtk.exe"
def sh(cmd, cwd, env=ENV, timeout=600):
    t = time.time(); p = subprocess.run(["bash", "-c", cmd], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    return p.returncode, (p.stdout + p.stderr), round(time.time() - t, 2)
def rewrite(cmd, cwd):
    p = subprocess.run([RTK, "rewrite", "--", cmd], cwd=cwd, env=ENV, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return (p.stdout.strip() if p.returncode in (0, 3) else None), p.returncode
ONLY = sys.argv[1].split(",") if len(sys.argv) > 1 else None
OUT = sys.argv[2] if len(sys.argv) > 2 else "rtk_results.json"
def w(path, text):
    if ONLY: return  # re-run of selected cases without temporary failing files
    os.makedirs(os.path.dirname(path), exist_ok=True); open(path, "w", encoding="utf-8", newline="\n").write(text)
cases = []; cleanup = []
def case(**k): cases.append(k)
# ---- Peephole (PR #86 clone) ----
w(PEE + "/tests/zzRtkFail.test.ts", 'import { describe, expect, it } from "vitest"\ndescribe("tmp failing suite", () => {\n  it("addition is wrong", () => {\n    expect(2 + 2).toBe(5)\n  })\n  it("object diff", () => {\n    expect({ a: 1, b: { c: [1, 2, 3], d: "x" } }).toEqual({ a: 1, b: { c: [1, 2, 4], d: "y" } })\n  })\n  it("throws", () => {\n    const f = (): never => {\n      throw new Error("boom from f")\n    }\n    f()\n  })\n  it("passes", () => {\n    expect(1).toBe(1)\n  })\n})\n')
many = 'import { expect, it } from "vitest"\n' + "".join('it("case %d", () => {\n  expect("MARKER_%d actual").toBe("MARKER_%d expected")\n})\n' % (i, i, i) for i in range(1, 13))
w(PEE + "/tests/zzRtkMany.test.ts", many)
w(PEE + "/services/zzRtkType.ts", 'export const a: number = "x"\nexport function f(n: number): string {\n  return n\n}\nconst arr: number[] = [1]\nexport const b: number = arr[0]\nf("s")\n')
w(PEE + "/services/zzRtkLint.ts", 'export function g(a: any, unused: number) {\n  var x = 1\n  return a\n}\n')
w(PEE + "/services/zzRtkFmt.ts", 'export const   z  =  {a:1,\n b:2}\n')
cleanup += [PEE + "/tests/zzRtkFail.test.ts", PEE + "/tests/zzRtkMany.test.ts", PEE + "/services/zzRtkType.ts", PEE + "/services/zzRtkLint.ts", PEE + "/services/zzRtkFmt.ts"]
has = lambda *pats: (lambda t: [bool(re.search(p, t, re.I | re.S)) for p in pats])
case(id="vitest-pass-all", repo=PEE, cmd="npx vitest run", chk=has(r"3374|3,374"), note="3,374 tests pass; native = agent reporter inside Claude Code")
case(id="vitest-3fail", repo=PEE, cmd="npx vitest run tests/zzRtkFail.test.ts", chk=has(r"addition is wrong", r"object diff", r"throws", r"expected 4 to be 5", r"boom from f", r"zzRtkFail\.test\.ts:\d+", r"c.{0,40}3.{0,40}4|-\s*4,\s*\n\+\s*3,", r"3\D{0,15}fail|fail\D{0,15}3", r"1\D{0,15}pass|pass\D{0,15}1"), note="assertion, diff, source location, counts")
case(id="vitest-12fail", repo=PEE, cmd="npx vitest run tests/zzRtkMany.test.ts", chk=has(*[r"MARKER_%d\b" % i for i in range(1, 13)]), note="issue #1813: only the first few failures kept?")
case(id="tsc-3err", repo=PEE, cmd="npx tsc --noEmit", chk=has(r"TS2322", r"TS2345", r"TS2532|TS2322.*TS2322", r"zzRtkType\.ts.{0,6}[:(]\s*1\b", r"zzRtkType\.ts.{0,6}[:(]\s*3\b", r"zzRtkType\.ts.{0,6}[:(]\s*6\b|zzRtkType\.ts.{0,6}[:(]\s*7\b"), note="3+ type errors with file:line")
case(id="eslint-errors", repo=PEE, cmd="npx eslint services/zzRtkLint.ts", chk=has(r"no-explicit-any", r"no-unused-vars", r"no-var|prefer-const", r"zzRtkLint\.ts", r"\b1:\d+|\b2:\d+"), note="rule ids and positions")
case(id="prettier-fail", repo=PEE, cmd="npx prettier --check services/zzRtkFmt.ts", chk=has(r"zzRtkFmt\.ts"), note="unformatted file named")
case(id="git-diff-pr", repo=PEE, cmd="git diff %s..HEAD" % BASE, chk="gitdiff", note="10 files, added lines")
case(id="git-log-20", repo=PEE, cmd="git log -20", chk="gitlog", note="20 subjects")
case(id="git-status", repo=PEE, cmd="git status", chk="gitstatus", note="modified/untracked names")
case(id="npm-test-script", repo=PEE, cmd="npm test", chk=has(r"3374|3,374"), note="what Peephole agents run: not rewritten by the hook")
case(id="npm-run-typecheck", repo=PEE, cmd="npm run -s typecheck", chk=has(r"TS2322", r"TS2345"), note="script form")
# ---- Cogic copy: reading commands the logs show ----
case(id="grep-recursive", repo=COG, cmd="grep -rn GraphScene webview-ui/src src --include=*.ts --include=*.tsx", chk="grep", note="locations file:line")
case(id="cat-file", repo=COG, cmd="cat src/shared/obstacleRoute.ts", chk="cat", note="source lines")
case(id="head-file", repo=COG, cmd="head -120 src/shared/obstacleRoute.ts", chk="cat120", note="first 120 lines")
def checks(c, native, rtk_out):
    if callable(c["chk"]): return c["chk"](native), c["chk"](rtk_out)
    kind = c["chk"]
    if kind == "gitdiff":
        files = subprocess.run(["git", "diff", "--name-only", BASE + "..HEAD"], cwd=PEE, capture_output=True, text=True).stdout.split()
        added = [l[1:].strip() for l in subprocess.run(["git", "diff", BASE + "..HEAD"], cwd=PEE, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.splitlines() if l.startswith("+") and not l.startswith("+++") and len(l.strip()) > 25][:60]
        f = lambda t: [os.path.basename(x) in t for x in files] + [a in t for a in added]
        return f(native), f(rtk_out)
    if kind == "gitlog":
        subs = subprocess.run(["git", "log", "-20", "--format=%s"], cwd=PEE, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.splitlines()
        hs = subprocess.run(["git", "log", "-20", "--format=%h"], cwd=PEE, capture_output=True, text=True).stdout.split()
        f = lambda t: [s[:40] in t for s in subs] + [h[:7] in t for h in hs]
        return f(native), f(rtk_out)
    if kind == "gitstatus":
        names = ["zzRtkFail.test.ts", "zzRtkMany.test.ts", "zzRtkType.ts", "zzRtkLint.ts", "zzRtkFmt.ts"]
        f = lambda t: [n in t for n in names]; return f(native), f(rtk_out)
    if kind == "grep":
        locs = sorted({re.match(r"([^:]+):(\d+):", l).groups() for l in native.splitlines() if re.match(r"([^:]+):(\d+):", l)})
        f = lambda t: [(os.path.basename(p) in t and (":%s" % n in t or re.search(r"\b%s\b" % n, t))) for p, n in locs]; return f(native), f(rtk_out)
    if kind in ("cat", "cat120"):
        src = open(COG + "/src/shared/obstacleRoute.ts", encoding="utf-8").read().split("\n")
        src = src[:120] if kind == "cat120" else src
        code = [l.strip() for l in src if l.strip() and not l.strip().startswith(("//", "*", "/*"))]
        norm = lambda t: re.sub(r"\s+", " ", t)
        f = lambda t: [norm(c) in norm(t) for c in code]; return f(native), f(rtk_out)
rows = []
for c in cases:
    if ONLY and c["id"] not in ONLY: continue
    rcmd, rcode = rewrite(c["cmd"], c["repo"]); row = {"id": c["id"], "cmd": c["cmd"], "rewrite": rcmd, "rewriteExit": rcode, "note": c["note"]}
    ncode, ntxt, nsec = sh(c["cmd"], c["repo"]); row.update(nativeExit=ncode, nativeBytes=len(ntxt.encode()), nativeSec=nsec)
    if rcmd:
        xcode, xtxt, xsec = sh(rcmd, c["repo"]); row.update(rtkExit=xcode, rtkBytes=len(xtxt.encode()), rtkSec=xsec)
        a, b = checks(c, ntxt, xtxt); row.update(nativeKept="%d/%d" % (sum(a), len(a)), rtkKept="%d/%d" % (sum(b), len(b)), nativeKeptN=sum(a), nativeTotal=len(a), rtkKeptN=sum(b))
        row["rtkText"] = xtxt[:1500]; row["nativeText"] = ntxt[:600]
    else: row["rtkText"] = None
    rows.append(row); print("%-18s rewrite[%s] native %7d B exit %s | rtk %s" % (c["id"], rcode, row["nativeBytes"], ncode, ("%7d B exit %s kept %s of native-kept %s" % (row["rtkBytes"], row["rtkExit"], row["rtkKept"], row["nativeKept"])) if rcmd else "not rewritten"), flush=True)
for p in cleanup:
    try: os.remove(p)
    except OSError: pass
json.dump(rows, open(R + "/" + OUT, "w", encoding="utf-8"), indent=1)
