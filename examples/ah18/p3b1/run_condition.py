#!/usr/bin/env python3
"""Run ONE pilot condition end to end (glue only): clone, run, audit, snapshot, record. Real model calls happen here; run it only for an approved condition.

  run_condition.py COND   with COND in A, A+, B, C. Fixed layout under RUNS (C:/dev/harness-runs/ah18-p3b1): runs/COND/{wt,out,state,evidence,record.json}.
No retry is performed by this script; a failed run stays failed.
"""
import hashlib
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RUNS = "C:/dev/harness-runs/ah18-p3b1"
SRC = "C:/dev/Peephole"
START = "94dc11b2158327321056b6f2d447111f7ab3a278"
HARNESS = {"B": "C:/dev/harness-runs/ah18-harness-B", "C": "C:/dev/harness-opt"}
CONTEXT = ["services/preview-worker/workerLog.ts", "types/preview.ts#L30-L45", "tests/previewWorkerLog.test.ts#L1-L80", "docs/P3_OBSERVABILITY_INVENTORY.md"]
SCOPE = ["services/preview-worker/workerMetrics.ts", "tests/previewWorkerMetrics*.test.ts"]
MODEL = "claude-sonnet-5-5"
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
import audit_access  # noqa: E402


def run(cmd, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def models_in(logs):
    found = set()
    for log in logs:
        with open(log, "rb") as handle:
            for line in handle.read().decode("utf-8", "replace").splitlines():
                if line.startswith("{") and '"modelUsage"' in line:
                    try:
                        found |= set((json.loads(line).get("modelUsage") or {}).keys())
                    except ValueError:
                        pass
    return sorted(found)


def main(cond, label=None):
    label = label or cond.replace("+", "plus")  # a re-run of a condition gets its own directory; earlier directories are never touched
    base = os.path.join(RUNS, "runs", label)
    wt, out, state, evidence = (os.path.join(base, n) for n in ("wt", "out", "state", "evidence"))
    os.makedirs(base)
    record = {"condition": cond, "startedAt": time.strftime("%Y-%m-%d %H:%M:%S"), "worktree": wt, "startCommit": START, "steps": []}
    t0 = time.monotonic()
    prep = run([sys.executable, os.path.join(HERE, "prepare_clone.py"), SRC, START, wt, "--npm-ci"])
    record["cloneAndInstallSeconds"] = round(time.monotonic() - t0, 1)
    record["clone"] = prep.stdout.strip()[-400:]
    if prep.returncode:
        raise SystemExit("clone failed: " + prep.stdout + prep.stderr)
    prompt = os.path.join(RUNS, "prompt.md")
    logs = []
    t1 = time.monotonic()
    if cond in ("A", "A+"):
        cmd = [sys.executable, os.path.join(HERE, "run_plain.py"), "--worktree", wt, "--prompt-file", prompt, "--out", out, "--cap", "300000", "--timeout", "1800", "--model", MODEL]
        if cond == "A+":
            cmd.append("--gate")
        done = run(cmd)
        record["launcher"] = {"exit": done.returncode, "stdout": done.stdout[-1500:], "stderr": done.stderr[-800:]}
        logs = [os.path.join(out, "stdout.log")]
        if cond == "A+":
            gate = os.path.join(out, "gate-count.txt")
            record["gateContinuations"] = int(open(gate).read() or 0) if os.path.exists(gate) else 0
    else:
        h = HARNESS[cond]
        spec = os.path.join(base, "spec.json")
        digest = open(os.path.join(RUNS, "trusted", "profile.digest")).read().strip()
        made = run([sys.executable, os.path.join(HERE, "..", "make_spec.py"), "--condition", cond, "--product", "peephole", "--project", wt, "--sha", START,
                    "--task-id", "p3b1", "--run-id", "p3b1-%s-1" % label, "--prompt-file", prompt, "--scope"] + SCOPE + ["--context"] + CONTEXT +
                   ["--checks-profile", os.path.join(RUNS, "trusted", "profile.json"), "--checks-digest", digest, "--checks-output", evidence, "--out", spec])
        if made.returncode:
            raise SystemExit(made.stderr)
        env = dict(os.environ, AH_ALLOW_REAL_HOST_EXECUTION="1")
        ah = os.path.join(h, "tools", "ah.py")
        first = run([sys.executable, ah, "workflow", "run", spec, "--state-root", state, "--allow-real-hosts", "--report", "json"], env=env)
        pend = json.loads(first.stdout).get("pendingApproval")
        record["steps"].append({"run": json.loads(first.stdout).get("state")})
        if pend:
            run([sys.executable, ah, "workflow", "approve", "p3b1-%s-1" % label, "--state-root", state, "--digest", pend["digest"], "--approver",
                 "owner (chat approval of the AH-18 Peephole P3B-1 pilot, condition %s)" % cond], env=env)
            last = run([sys.executable, ah, "workflow", "resume", spec, "--state-root", state, "--allow-real-hosts", "--report", "json"], env=env)
            record["finalState"] = json.loads(last.stdout)
            record["resumeStderr"] = last.stderr[-500:]
        usage = run([sys.executable, ah, "workflow", "usage", "p3b1-%s-1" % label, "--state-root", state, "--report", "json"], env=env)
        record["usage"] = json.loads(usage.stdout) if usage.stdout.strip().startswith("{") else usage.stdout[-500:]
        for root, _, files in os.walk(os.path.join(state, "p3b1-%s-1" % label, "host-logs")):
            logs += [os.path.join(root, f) for f in files if f.startswith("stdout")]
    record["runSeconds"] = round(time.monotonic() - t1, 1)
    others = ["ah18-p3b1/runs/" + d.lower() + "/" for d in os.listdir(os.path.join(RUNS, "runs")) if d != label]
    forbid = others + ["ah18-prepcheck", "ah18-guard", "harness-opt", "agent-harness", "ah18-harness-b", "ah18-p3b1/trusted", "ah18-p3b1/prompt"]
    forbid = [f for f in forbid if f]
    record["audit"] = audit_access.audit(logs, wt, forbid) if logs else {"verdict": "NO_LOG"}
    record["modelIdsSeen"] = models_in(logs)
    record["modelOk"] = record["modelIdsSeen"] == [MODEL] or (cond in ("B", "C") and MODEL in record["modelIdsSeen"] and len(record["modelIdsSeen"]) == 1)
    run(["git", "-C", wt, "add", "-A"])
    snap = run(["git", "-C", wt, "-c", "user.email=ah18@local", "-c", "user.name=ah18", "commit", "-q", "-m", "candidate snapshot (condition %s)" % cond])
    record["candidate"] = {"commit": run(["git", "-C", wt, "rev-parse", "HEAD"]).stdout.strip(), "tree": run(["git", "-C", wt, "rev-parse", "HEAD^{tree}"]).stdout.strip(),
                           "changedFiles": run(["git", "-C", wt, "diff", "--name-status", START, "HEAD"]).stdout.split("\n"), "snapshotNote": snap.stdout[-200:]}
    record["finishedAt"] = time.strftime("%Y-%m-%d %H:%M:%S")
    record["wallSecondsTotal"] = round(time.monotonic() - t0, 1)
    with open(os.path.join(base, "record.json"), "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=1, default=str)
    print(json.dumps({k: record.get(k) for k in ("condition", "runSeconds", "finalState", "audit", "modelIdsSeen", "modelOk", "candidate", "launcher", "gateContinuations")}, default=str)[:3500])


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
