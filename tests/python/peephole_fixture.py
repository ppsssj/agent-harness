"""Synthetic, Peephole-shaped evidence tree for importer tests (no real project data)."""
import hashlib
import io
import json
import os
import statistics
import subprocess
import sys
import tarfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "profiles", "peephole"))
import importer as im  # noqa: E402

CELLS = [("instr", 1, 6), ("instr", 2, 6), ("instr", 3, 6), ("stock", 3, 6)]
METRICS = ("makespan_s", "e2e_med_s", "jobs_min")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def condition(run, mode, w, r, makespan_ms, order):
    jobs = [{"jobId": "job-%s-%d" % (run, i), "status": "ready", "errorCode": None, "e2eMs": int(makespan_ms * (0.5 + i * 0.02))} for i in range(6)]
    return {"ts": 1798520000000 + order * 1000, "kind": "condition", "name": "%s-W%dxR%d" % (mode, w, r), "mode": mode, "workers": w, "requests": r, "order": order,
            "makespanMs": makespan_ms, "failed": 0, "jobs": jobs, "segMs": {"allocate": {"minMedMax": [1, makespan_ms // 40, 9]}, "destroy": {"minMedMax": [1, 700, 9]}},
            "host": {"dirtyMaxMb": 100.0 + w, "iowaitMax": 9.0, "diskUtilMax": 80.0}, "deviceWrittenTotalMb": 2000.0 + w, "flushSeconds": 0.0,
            "residue": {"containers": 0, "loops": 0, "netns": 0}, "residueClean": True}


def events_text(run, scale, offset, cells=CELLS):
    lines = [json.dumps({"ts": 1798520000000, "kind": "start", "runId": run}, separators=(",", ":")), json.dumps({"ts": 1798520000500, "kind": "residue-before-all", "containers": 0, "loops": 0}, separators=(",", ":"))]
    for order, (mode, w, r) in enumerate(cells, 1):
        base = (100000 // w) * (103 if mode == "stock" else 100) // 100
        lines.append(json.dumps(condition(run, mode, w, r, int(base * scale) + offset * 50, order), separators=(",", ":")))
    lines.append(json.dumps({"ts": 1798529999999, "kind": "residue-final", "containers": 0, "loops": 0}, separators=(",", ":")))
    lines.append(json.dumps({"ts": 1798530000000, "kind": "end"}, separators=(",", ":")))
    return "\n".join(lines) + "\n"


def run_git(repo, *args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", repo, *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def make_repo(path):
    os.makedirs(path)
    run_git(path, "init", "-q")
    for name in ("a", "b"):
        with open(os.path.join(path, name + ".txt"), "w") as handle:
            handle.write(name)
        run_git(path, "add", ".")
        run_git(path, "commit", "-q", "-m", name)
    return run_git(path, "rev-parse", "--short=8", "HEAD~1"), run_git(path, "rev-parse", "--short=8", "HEAD")


def build(root, repo_path):
    """Create <root>/P2B and <root>/P1B consistent with the importer's group config. Returns (subject_short, baseline_short)."""
    cand_short, base_short = make_repo(repo_path)
    cfg = im.GROUPS["P2B"]
    plan = {"p1b-p2bA0": (0.65, 0, [("stock", 1, 1)]), "p1b-p2bD1": (0.65, 0, [("instr", 3, 6)]), "p1b-p2bS1": (0.65, 0, [("instr", 3, 6)]),
            "p1b-p2bS2": (0.65, 0, [("instr", 3, 6)]), "p1b-p2bS3": (0.65, 0, [("instr", 3, 6)])}
    texts = {}
    for i, run in enumerate(cfg["candidate"]):
        texts[run] = events_text(run, 0.65, i)
    for i, run in enumerate(cfg["control"]):
        texts[run] = events_text(run, 1.0, i)
    for run, (scale, off, cells) in plan.items():
        texts[run] = events_text(run, scale, off, cells)
    base_texts = {run: events_text(run, 1.0, i) for i, run in enumerate(cfg["baseline"]["runs"])}

    def put(rel, data):
        full = os.path.join(root, *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as handle:
            handle.write(data)
        return data

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for run, text in texts.items():
            data = text.encode("utf-8")
            info = tarfile.TarInfo(run + "/events.jsonl")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    tgz = put("P2B/p2b-logs.tgz", buf.getvalue())
    manifest = {"p2b-logs.tgz": sha(tgz)}
    for name in cfg["outputs"]:
        run = name.split("/")[-1].split("-")[1]
        product = cand_short if run.startswith("A") else base_short
        head = "== P2B run p2b%s ref=%s plan=[x] 2026-12-29T13:00:00+09:00\nproduct: %s | files differing\nharness rc=0 (5s) taskset=[] plan=[x]\nrun rc=0\n" % (run, product[:7], product)
        manifest["scripts/" + os.path.basename(name)] = sha(put(name, head.encode("utf-8")))
    tests = ("wsl-pro before: active\nboot 451aff2b | 2026-12-29T13:37:51+09:00 | git %s perf/p2b-rootfs-cp-a dirty=0\n\n"
             "############ G1-sandbox-all (tests/realGvisorSandbox.test.ts)\nrc=0 (70s) [124=timeout]\n Test Files  1 passed (1)\n      Tests  15 passed (15)\n\n"
             "############ G2-adversarial (tests/realGvisorMaliciousScript.test.ts)\nrc=0 (13s) [124=timeout]\n Test Files  1 passed (1)\n      Tests  5 passed (5)\n\n"
             "############ G3-backend-runtime (tests/realBackendRuntime.test.ts)\nrc=0 (19s) [124=timeout]\n Test Files  1 passed (1)\n      Tests  4 passed (4)\n" % cand_short)
    for n, rel in enumerate(cfg["tests"]):
        manifest["scripts/" + os.path.basename(rel)] = sha(put(rel, (tests + "# transcript %d\n" % n).encode("utf-8")))
    # the report: reproduce the project's analysis format from the same data
    cand = [c for r in cfg["candidate"] for c in im.conditions_from_events(texts[r], r)]
    ctrl_base = [c for r, t in base_texts.items() for c in im.conditions_from_events(t, r)]
    ctrl_same = [c for r in cfg["control"] for c in im.conditions_from_events(texts[r], r)]
    lines = ["﻿", "=== A1 (cp -a only) vs ACCEPTED P1 BASELINE (3 independent runs, instrumented, R=6) ==="]
    for mode, w, r in CELLS:
        if mode != "instr":
            continue
        lines += report_lines(ctrl_base, cand, mode, w, r)
    lines += ["", "=== A1 stock W3xR6 vs accepted P1 baseline stock cell ==="] + report_lines(ctrl_base, cand, "stock", 3, 6, ("makespan_s", "e2e_med_s"))
    lines += ["", "=== A1 (cp -a only) vs SAME-SESSION CONTROL (unchanged product, new harness; control n=2 per cell: indicative only) ==="]
    for mode, w, r in CELLS[:1]:
        lines += report_lines(ctrl_same, cand, mode, w, r, ("makespan_s",))
    lines += ["", "=== integrity of every condition ==="]
    report = put("P2B/scripts/p2b-analysis-full.txt", "\n".join(lines).encode("utf-8"))
    manifest["scripts/p2b-analysis-full.txt"] = sha(report)
    put("P2B/SHA256SUMS", ("\n".join("%s *./%s" % (h, p) for p, h in sorted(manifest.items())) + "\n").encode("utf-8"))
    base_manifest = {}
    for run, text in base_texts.items():
        base_manifest["wsl-logs/%s/events.jsonl" % run] = sha(put("P1B/wsl-logs/%s/events.jsonl" % run, text.encode("utf-8")))
    out = "pre-rest 180s\nboot_id=x | VM up 1s | 2026-12-29T00:50:04+09:00 | git %s | load1 0.06\nharness rc=0 (574s) taskset=[]\n" % base_short
    base_manifest["outputs/p1b-rep1-output.txt"] = sha(put("P1B/outputs/p1b-rep1-output.txt", out.encode("utf-8")))
    put("P1B/SHA256SUMS.txt", ("\n".join("%s  %s" % (h, p) for p, h in sorted(base_manifest.items())) + "\n").encode("utf-8"))
    return cand_short, base_short


def report_lines(ctrl_conds, cand_conds, mode, w, r, metrics=METRICS):
    out = []
    for metric in metrics:
        c = im.cell_samples(ctrl_conds, mode, w, r, metric)
        k = im.cell_samples(cand_conds, mode, w, r, metric)
        v = im.verdict(c, k, metric)
        if not v:
            continue
        out.append("%s-W%dxR%d %-22s ctrl %.1f [%.1f..%.1f] n=%d (noise %.0f%%) | cand %.1f [%.1f..%.1f] n=%d | %+.0f%% | %s" % (
            mode, w, r, metric, v["ctrl_median"], min(c), max(c), len(c), 100 * v["noise"], v["cand_median"], min(k), max(k), len(k), 100 * v["rel"], v["verdict"]))
    return out


def tree_hashes(root):
    out = {}
    for base, _, files in os.walk(root):
        for name in files:
            p = os.path.join(base, name)
            with open(p, "rb") as handle:
                out[os.path.relpath(p, root)] = (sha(handle.read()), os.stat(p).st_mtime_ns)
    return out
