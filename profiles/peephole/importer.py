#!/usr/bin/env python3
"""Peephole evidence importer (project-specific; lives outside agent-harness core).

Reads a Peephole evidence group READ-ONLY and writes a NEW directory with:
  evidence/raw/...      byte-identical copies of the raw files that were used (hash-checked against the project's own manifests)
  evidence/derived/...  ah.* evidence files derived from the raw data (measurements, job results, residue, test results)
  bundle.json           an ah.evidence.v1 bundle whose claims are the numbers the project's own report states
  import-report.json    findings the importer itself raised, claims it could not map, and the identity it used

It never writes inside the evidence root and never changes the verification policy; verification is done by
`tools/ah.py evidence verify` with the policy of profiles/peephole/profile.json.
Standard library plus agent_harness only.
"""
import argparse
import collections
import functools
import hashlib
import io
import json
import os
import re
import statistics
import subprocess
import sys
import tarfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("AH_TOOLS_DIR") or os.path.join(HERE, "..", "..", "tools"))

from agent_harness import safepath  # noqa: E402

MAX_READ = 512 * 1024 * 1024
LOWER = {"makespan_s", "e2e_med_s", "allocate_ms", "walk_ms", "copy_ms", "destroy_ms", "deviceWrittenTotalMb", "dirtyMaxMb", "flushSeconds", "iowaitMax", "diskUtilMax"}
HOST_KEYS = ("dirtyMaxMb", "iowaitMax", "diskUtilMax")
COND_KEYS = ("deviceWrittenTotalMb", "flushSeconds")
SUPPORTED = ("makespan_s", "jobs_min", "e2e_med_s", "allocate_ms", "destroy_ms") + COND_KEYS + HOST_KEYS
PEEPHOLE_CHECKS = {  # test section name -> profile check id
    "G1-sandbox-all": "real-gvisor-sandbox", "G2-adversarial": "real-gvisor-adversarial", "G3-backend-runtime": "real-backend-runtime"}
REQUIRED_CHECKS = ("format", "lint", "typecheck", "unit-tests", "real-gvisor-sandbox", "real-gvisor-adversarial", "real-backend-runtime")

GROUPS = {
    "P2B": {
        "manifest": "P2B/SHA256SUMS", "tgz": "P2B/p2b-logs.tgz", "report": "P2B/scripts/p2b-analysis-full.txt",
        "outputs": ["P2B/scripts/p2b-%s-output.txt" % n for n in ("A0", "A1", "A2", "A3", "C1", "C2", "D1", "S1", "S2", "S3")],
        "tests": ["P2B/scripts/p2b-real-output.txt", "P2B/scripts/p2b-real-tip-output.txt"],
        "candidate": ["p1b-p2bA1", "p1b-p2bA2", "p1b-p2bA3"], "control": ["p1b-p2bC1", "p1b-p2bC2"],
        "all_runs": ["p1b-p2bA0", "p1b-p2bA1", "p1b-p2bA2", "p1b-p2bA3", "p1b-p2bC1", "p1b-p2bC2", "p1b-p2bD1", "p1b-p2bS1", "p1b-p2bS2", "p1b-p2bS3"],
        "subject_output": "P2B/scripts/p2b-A1-output.txt",
        "baseline": {"manifest": "P1B/SHA256SUMS.txt", "runs": ["p1b-rep1", "p1b-rep2", "p1b-rep3"], "dir": "P1B/wsl-logs",
                     "output": "P1B/outputs/p1b-rep1-output.txt"},
    },
    "P2C": {
        "manifest": "P2C/SHA256SUMS", "tgz": "P2C/p2c-logs.tgz", "report": None,
        "outputs": ["P2C/scripts/p2c-%s-output.txt" % n for n in ("E1", "E2", "E3", "F1", "F2", "F3")],
        "tests": ["P2C/scripts/p2c-real-output.txt"],
        "candidate": ["p1b-p2cF1", "p1b-p2cF2", "p1b-p2cF3"], "control": [],
        "all_runs": ["p1b-p2cE1", "p1b-p2cE2", "p1b-p2cE3", "p1b-p2cF1", "p1b-p2cF2", "p1b-p2cF3"],
        "subject_output": "P2C/scripts/p2c-F1-output.txt",
        "baseline": None,
    },
}


# ---------------------------------------------------------------- read-only source
class Source:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        if not os.path.isdir(self.root):
            raise SystemExit("evidence root is not a directory: %s" % root)
        self._cache = {}

    def read(self, rel):
        if rel not in self._cache:  # each file is read (and checked for symlinks/reparse points) once per run
            self._cache[rel] = safepath.read_evidence(self.root, rel, MAX_READ)
        return self._cache[rel]

    def exists(self, rel):
        try:
            self.read(rel)
            return True
        except (FileNotFoundError, safepath.PathRejected):
            return False


def decode(data):
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    return data.decode("utf-8-sig", "replace")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse_manifest(text):
    entries = {}
    for line in text.splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})\s+\*?(?:\./)?(.+?)\s*$", line)
        if m:
            entries[m.group(2).replace("\\", "/")] = m.group(1).lower()
    return entries


# ------------------------------------------------------------------- raw loading
def conditions_from_events(text, run):
    out = []
    for line in text.splitlines():
        if '"kind":"condition"' in line:
            e = json.loads(line)
            e["_run"] = run
            out.append(e)
    return out


def start_and_end_ts(text):
    stamps = [json.loads(l).get("ts") for l in text.splitlines() if l.strip().startswith("{")]
    stamps = [t for t in stamps if isinstance(t, (int, float))]
    return (min(stamps), max(stamps)) if stamps else (None, None)


def load_tgz_runs(data, wanted):
    runs, raw_members = {}, {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        for member in tar.getmembers():
            if member.isfile() and member.name.endswith("/events.jsonl"):
                run = member.name.split("/")[0]
                if run in wanted:
                    raw_members[run] = tar.extractfile(member).read()
    for run, raw in raw_members.items():
        text = raw.decode("utf-8")
        runs[run] = {"text": text, "conditions": conditions_from_events(text, run), "events_sha": sha(raw)}
    return runs


def metric_values(c):
    js, seg, h = c["jobs"], c.get("segMs") or {}, c.get("host") or {}
    m = {"makespan_s": c["makespanMs"] / 1000.0, "jobs_min": 6 / (c["makespanMs"] / 60000.0)}
    if js:
        m["e2e_med_s"] = statistics.median([j["e2eMs"] for j in js]) / 1000.0
    for name, key in (("allocate_ms", "allocate"), ("destroy_ms", "destroy")):
        mmm = (seg.get(key) or {}).get("minMedMax")
        if mmm:
            m[name] = mmm[1]
    for k in HOST_KEYS:
        if k in h:
            m[k] = h[k]
    for k in COND_KEYS:
        if k in c:
            m[k] = c[k]
    return m


def cell_samples(conds, mode, workers, requests, metric):
    return [metric_values(c)[metric] for c in conds if c["mode"] == mode and c["workers"] == workers and c["requests"] == requests and metric in metric_values(c)]


def verdict(ctrl, cand, key):
    """The project's own improvement rule (profile.performance.improvement), reproduced so verdict text can be re-derived."""
    if len(ctrl) < 2 or len(cand) < 2:
        return None
    cm, km = statistics.median(ctrl), statistics.median(cand)
    noise = (max(ctrl) - min(ctrl)) / cm if cm else 0
    den = cm if cm else 1e-9
    rel = (cm - km) / den if key in LOWER else (km - cm) / den
    thr, noisy = max(0.10, 2 * noise), noise > 0.30
    better = (max(cand) < min(ctrl)) if key in LOWER else (min(cand) > max(ctrl))
    worse = (min(cand) > max(ctrl)) if key in LOWER else (max(cand) < min(ctrl))
    if worse and abs(rel) >= 0.10:
        v = "WORSE"
    elif abs(rel) < 0.10 or not (better or worse):
        v = "NOT DISTINGUISHABLE" if abs(rel) < thr or not better else "UNCONFIRMED"
    elif noisy:
        v = "UNCONFIRMED (noisy control)"
    elif rel >= thr and better:
        v = "IMPROVED"
    else:
        v = "UNCONFIRMED (change < max(10%%, 2 x noise=%.0f%%))" % (100 * thr)
    return {"ctrl_median": cm, "cand_median": km, "rel": rel, "noise": noise, "verdict": v}


LINE = re.compile(r"^(?P<mode>instr|stock)-W(?P<w>\d+)xR(?P<r>\d+) (?P<metric>\w+)\s+ctrl (?P<cm>-?[\d.]+) \[(?P<cmin>-?[\d.]+)\.\.(?P<cmax>-?[\d.]+)\] n=(?P<cn>\d+) "
                  r"\(noise (?P<noise>\d+)%\) \| cand (?P<km>-?[\d.]+) \[(?P<kmin>-?[\d.]+)\.\.(?P<kmax>-?[\d.]+)\] n=(?P<kn>\d+) \| (?P<pct>[+-]\d+)% \| (?P<verdict>.+?)\s*$")
SECTIONS = (  # (header regex, control group, candidate group)
    (re.compile(r"^=== A1 \(cp -a only\) vs ACCEPTED P1 BASELINE"), "baseline", "candidate"),
    (re.compile(r"^=== A1 stock W3xR6 vs accepted P1 baseline stock cell"), "baseline", "candidate"),
    (re.compile(r"^=== A1 \(cp -a only\) vs SAME-SESSION CONTROL"), "control", "candidate"),
)


def parse_report(text):
    """Return (claims, skipped_sections, other_lines). claims: list of dict with section index and parsed numbers."""
    claims, skipped, current, section_lines = [], [], None, collections.Counter()
    for raw in text.splitlines():
        line = raw.strip("\ufeff \t\r")
        if line.startswith("==="):
            current = None
            for idx, (rx, _, _) in enumerate(SECTIONS):
                if rx.search(line):
                    current = idx
            if current is None:
                skipped.append(line.strip("= ").strip()[:90] or "(unnamed section)")
            continue
        m = LINE.match(line)
        if m and current is not None:
            d = m.groupdict()
            d["section"] = current
            claims.append(d)
        elif m:
            section_lines[skipped[-1] if skipped else "?"] += 1
    return claims, skipped, section_lines


def parse_tests(text):
    """Split a '############ NAME (file)' transcript into sections with rc and vitest counts."""
    sections, current = [], None
    for line in text.splitlines():
        h = re.match(r"^#{6,}\s+(\S+)\s+\((.+)\)\s*$", line)
        if h:
            current = {"name": h.group(1), "file": h.group(2), "rc": None, "counts": None}
            sections.append(current)
            continue
        if current is None:
            continue
        rc = re.match(r"^rc=(\d+)\b", line.strip())
        if rc and current["rc"] is None:
            current["rc"] = int(rc.group(1))
        t = re.match(r"^\s*Tests\s+(.*?)\s*\((\d+)\)\s*$", line)
        if t and current["counts"] is None:
            parts = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|todo)", t.group(1))}
            current["counts"] = {"passed": parts.get("passed", 0), "failed": parts.get("failed", 0), "skipped": parts.get("skipped", 0) + parts.get("todo", 0),
                                 "total": int(t.group(2))}
    return sections


def output_facts(text):
    first = text.splitlines()[0] if text else ""
    product = None
    for pattern, haystack in ((r"product: (\w+)", text), (r"ref=([0-9a-f]{7,40})", first), (r"git ([0-9a-f]{7,40})", text)):
        found = re.search(pattern, haystack)
        if found:
            product = found.group(1)
            break
    ref = re.search(r"ref=(\S+)", first)
    return {"ref": ref.group(1) if ref else None, "product": product,
            "harness_rc": [int(x) for x in re.findall(r"harness rc=(\d+)", text)], "run_rc": [int(x) for x in re.findall(r"^run rc=(\d+)", text, re.M)],
            "git_boot": re.findall(r"\| git (\w+) (\S+) dirty=(\d+)", text)}


# --------------------------------------------------------------------- git (read-only)
@functools.lru_cache(maxsize=256)
def resolve_commit(short, repo):
    """Expand a short commit id with `git rev-parse` (read-only). repo is 'wsl:<distro>:<path>' or a local path."""
    if not short:
        return None
    if repo.startswith("wsl:"):
        _, distro, path = repo.split(":", 2)
        argv = ["wsl.exe", "-d", distro, "--", "git", "-c", "safe.directory=*", "-C", path, "rev-parse", "--verify", "--quiet", short + "^{commit}"]
    else:
        argv = ["git", "-c", "safe.directory=*", "-C", repo, "rev-parse", "--verify", "--quiet", short + "^{commit}"]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=60, shell=False)
    out = done.stdout.replace("\x00", "").strip()
    return out if done.returncode == 0 and re.match(r"^[0-9a-f]{40}$", out) else None


@functools.lru_cache(maxsize=256)
def changed_files(a, b, repo):
    """Files that differ between two commits (read-only `git diff --name-only`), or None when it cannot be determined."""
    if not (a and b and repo):
        return None
    tail = ["git", "-c", "safe.directory=*", "-C"]
    if repo.startswith("wsl:"):
        _, distro, path = repo.split(":", 2)
        argv = ["wsl.exe", "-d", distro, "--"] + tail + [path, "diff", "--name-only", a, b]
    else:
        argv = tail + [repo, "diff", "--name-only", a, b]
    done = subprocess.run(argv, capture_output=True, text=True, timeout=120, shell=False)
    return done.stdout.replace(chr(0), "").split() if done.returncode == 0 else None


# ------------------------------------------------------------------------ build
def iso(ms):
    return datetime.fromtimestamp(ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def jdump(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


class Out:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        os.makedirs(os.path.join(self.root, "evidence"), exist_ok=False)
        self.entries, self.paths = [], set()
        self.by_hash = {}

    def write(self, rel, data):
        full = os.path.join(self.root, "evidence", *rel.split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as handle:
            handle.write(data)
        return full

    def register_derived(self, eid, kind, rel, data, role="current", origin=None):
        """Derived documents with identical content are registered once (the verifier treats duplicate content as suspicious)."""
        digest = sha(data)
        if (digest, role) in self.by_hash:
            return self.by_hash[(digest, role)]
        self.by_hash[(digest, role)] = eid
        self.register(eid, kind, rel, data, role, origin)
        return eid

    def register(self, eid, kind, rel, data, role="current", origin=None):
        assert rel not in self.paths and all(e["id"] != eid for e in self.entries), eid
        self.paths.add(rel)
        self.write(rel, data)
        entry = {"id": eid, "kind": kind, "path": "evidence/" + rel, "sha256": sha(data)}
        if role != "current":
            entry["role"] = role
            entry["origin"] = origin
        self.entries.append(entry)
        return entry


def build(args):
    cfg = GROUPS[args.group]
    src = Source(args.evidence_root)
    out_root = os.path.abspath(args.out)
    if os.path.commonpath([out_root, src.root]) == src.root:
        raise SystemExit("--out must not be inside the evidence root (evidence is read-only)")
    findings, unsupported = [], []

    def finding(code, message, **extra):
        findings.append(dict({"code": code, "message": message}, **extra))

    # 1. integrity of every file used, against the project's own manifests
    manifests = {"group": parse_manifest(decode(src.read(cfg["manifest"])))}
    if cfg["baseline"]:
        manifests["baseline"] = parse_manifest(decode(src.read(cfg["baseline"]["manifest"])))
    group_dir = cfg["manifest"].split("/")[0]

    def manifest_check(rel, kind="group"):
        data = src.read(rel)
        base = group_dir if kind == "group" else cfg["baseline"]["manifest"].split("/")[0]
        key = rel[len(base) + 1:] if rel.startswith(base + "/") else rel
        listed = manifests[kind].get(key)
        if listed is None:
            finding("NOT_IN_MANIFEST", "file is not listed in the project's SHA-256 manifest", path=rel)
        elif listed != sha(data):
            finding("MANIFEST_HASH_MISMATCH", "file differs from the hash recorded in the project's manifest", path=rel, manifest=listed, actual=sha(data))
        return data

    for rel in sorted(manifests["group"]):
        full = group_dir + "/" + rel
        if not src.exists(full):
            finding("MANIFEST_FILE_MISSING", "listed in the manifest but not present", path=full)
        elif sha(src.read(full)) != manifests["group"][rel]:
            finding("MANIFEST_HASH_MISMATCH", "file differs from the hash recorded in the project's manifest", path=full)
    on_disk = set()
    for base, _, files in os.walk(os.path.join(src.root, group_dir)):
        for name in files:
            on_disk.add(os.path.relpath(os.path.join(base, name), os.path.join(src.root, group_dir)).replace(os.sep, "/"))
    for rel in sorted(on_disk - set(manifests["group"]) - {"SHA256SUMS", "SHA256SUMS.txt"}):
        finding("FILE_NOT_IN_MANIFEST", "present in the evidence directory but absent from its manifest", path=group_dir + "/" + rel)

    # 2. raw data
    tgz = manifest_check(cfg["tgz"])
    runs = load_tgz_runs(tgz, set(cfg["all_runs"]))
    for run in cfg["all_runs"]:
        if run not in runs:
            finding("RUN_LOGS_MISSING", "run directory has no events.jsonl in the archive", run=run)
    base_runs = {}
    if cfg["baseline"]:
        for run in cfg["baseline"]["runs"]:
            rel = "%s/%s/events.jsonl" % (cfg["baseline"]["dir"], run)
            data = manifest_check(rel, "baseline")
            base_runs[run] = {"text": data.decode("utf-8"), "conditions": conditions_from_events(data.decode("utf-8"), run), "events_sha": sha(data)}

    cand = [c for r in cfg["candidate"] for c in runs.get(r, {}).get("conditions", [])]
    ctrl_runs = [c for r in cfg["control"] for c in runs.get(r, {}).get("conditions", [])]
    base = [c for r in base_runs.values() for c in r["conditions"]]
    all_conditions = [c for r in runs.values() for c in r["conditions"]]

    # 3. identity: product commits seen in the project's own run outputs, expanded read-only
    outputs = {rel: output_facts(decode(manifest_check(rel))) for rel in cfg["outputs"] if src.exists(rel)}
    subject_short = outputs[cfg["subject_output"]]["product"]
    subject_commit = args.commit or resolve_commit(subject_short, args.git_repo) if args.git_repo or args.commit else None
    if not subject_commit:
        raise SystemExit("cannot determine the full commit for '%s'; pass --commit or --git-repo" % subject_short)
    baseline_commit = None
    if cfg["baseline"]:
        short = output_facts(decode(manifest_check(cfg["baseline"]["output"], "baseline")))["product"]
        baseline_commit = args.baseline_commit or resolve_commit(short, args.git_repo) if args.git_repo or args.baseline_commit else None
        if not baseline_commit:
            raise SystemExit("cannot determine the baseline commit; pass --baseline-commit or --git-repo")
    control_commit = None
    if cfg["control"]:
        control_commit = resolve_commit(outputs[cfg["outputs"][4]]["product"], args.git_repo) if args.git_repo else None
    run_id = "audit-%s" % args.group
    base_run_id = "audit-P1B-baseline"
    ctrl_run_id = "audit-%s-control" % args.group

    out = Out(args.out)
    claims = []

    # 4. raw copies (byte-identical)
    raw_kind = {".tgz": "other", ".txt": "log", ".jsonl": "log"}
    for rel in [cfg["tgz"], cfg["manifest"]] + ([cfg["report"]] if cfg["report"] else []) + cfg["tests"] + list(outputs):
        if not src.exists(rel):
            finding("RAW_FILE_MISSING", "expected raw file is not present", path=rel)
            continue
        data = src.read(rel)
        out.register("raw-" + re.sub(r"[^A-Za-z0-9]+", "-", rel).strip("-").lower(), raw_kind.get(os.path.splitext(rel)[1], "other"), "raw/" + rel, data)
    for run, r in base_runs.items():
        rel = "%s/%s/events.jsonl" % (cfg["baseline"]["dir"], run)
        out.register("raw-baseline-" + run, "log", "raw/" + rel, src.read(rel), role="baseline", origin={"runId": base_run_id, "commitSha": baseline_commit})

    # 5. jobs and residue (all conditions of the candidate runs; baseline and control as baseline-role evidence)
    def jobs_doc(conds, rid, commit):
        jobs = []
        for c in conds:
            for j in c["jobs"]:
                ok = j.get("status") == "ready" and not j.get("errorCode")
                jobs.append({"id": "%s/%s/%s" % (c["_run"], c["name"], j["jobId"]), "status": "succeeded" if ok else "failed"})
            for _ in range(int(c.get("failed", 0)) - sum(1 for j in c["jobs"] if not (j.get("status") == "ready" and not j.get("errorCode")))):
                jobs.append({"id": "%s/%s/unlisted-failure-%d" % (c["_run"], c["name"], len(jobs)), "status": "failed"})  # a reported failure with no job record still counts
        return {"schemaVersion": "ah.job-results.v1", "runId": rid, "commitSha": commit, "jobs": jobs}

    def residue_doc(group_runs, rid, commit):
        checks = []
        for run, r in group_runs.items():
            for line in r["text"].splitlines():
                if '"kind":"residue-' in line or '"kind":"condition"' in line:
                    e = json.loads(line)
                    res = e.get("residue") if e["kind"] == "condition" else {k: v for k, v in e.items() if k not in ("ts", "kind")}
                    label = e["kind"] if e["kind"] != "condition" else "condition:" + e["name"]
                    for key, value in (res or {}).items():
                        if isinstance(value, int) and not isinstance(value, bool):
                            checks.append({"name": "%s/%s/%s" % (run, label, key), "count": value})
                    if e["kind"] == "condition" and e.get("residueClean") is False:
                        checks.append({"name": "%s/%s/residueClean=false" % (run, label), "count": 1})
        return {"schemaVersion": "ah.residue.v1", "runId": rid, "commitSha": commit, "checks": checks}

    cand_runs = {r: runs[r] for r in cfg["candidate"] if r in runs}
    cand_jobs = jobs_doc(cand, run_id, subject_commit)
    out.register("jobs-candidate", "job-results", "derived/jobs-candidate.json", jdump(cand_jobs))
    residue = residue_doc(cand_runs, run_id, subject_commit)
    out.register("residue-candidate", "residue", "derived/residue-candidate.json", jdump(residue))
    nfail = sum(1 for j in cand_jobs["jobs"] if j["status"] == "failed")
    claims.append({"type": "jobs", "evidenceId": "jobs-candidate", "total": len(cand_jobs["jobs"]), "succeeded": len(cand_jobs["jobs"]) - nfail, "failed": nfail})
    dirty = any(ch["count"] > 0 for ch in residue["checks"])
    claims.append({"type": "residue", "evidenceId": "residue-candidate", "clean": not dirty})

    # 6. tests and checks from the project's real-test transcripts
    checks_seen = {}
    for rel in cfg["tests"]:
        if not src.exists(rel):
            continue
        text = decode(src.read(rel))
        facts = output_facts(text)
        boot = facts["git_boot"][0] if facts["git_boot"] else None
        test_commit = resolve_commit(boot[0], args.git_repo) if boot and args.git_repo else None
        for sec in parse_tests(text):
            check = PEEPHOLE_CHECKS.get(sec["name"])
            if not sec["counts"] or sec["rc"] is None:
                finding("TEST_SECTION_UNPARSEABLE", "no vitest summary or rc line in this section", path=rel, section=sec["name"])
                continue
            if not test_commit:
                finding("TEST_COMMIT_UNKNOWN", "cannot determine the commit this test transcript ran at", path=rel)
                continue
            eid = "tests-%s-%s" % (os.path.basename(rel).replace(".txt", ""), sec["name"].lower())
            doc = {"schemaVersion": "ah.test-results.v1", "runId": run_id, "commitSha": test_commit, "passed": sec["counts"]["passed"], "failed": sec["counts"]["failed"],
                   "skipped": sec["counts"]["skipped"]}
            eid = out.register_derived(eid, "test-results", "derived/%s.json" % eid, jdump(doc))
            if sec["rc"] != 0:
                finding("TEST_SECTION_NONZERO_RC", "section exited non-zero", path=rel, section=sec["name"], rc=sec["rc"])
            if check and check not in checks_seen:
                checks_seen[check] = (eid, sec["rc"] == 0 and sec["counts"]["failed"] == 0)
            if check:
                claims.append({"type": "tests", "evidenceId": eid, "passed": doc["passed"], "failed": doc["failed"], "skipped": doc["skipped"]})
    test_commits = sorted({json.loads(read_text(os.path.join(out.root, "evidence", *e["path"].split("/")[1:])))["commitSha"]
                           for e in out.entries if e["kind"] == "test-results"})
    for tc in test_commits:
        if tc != subject_commit:
            files = changed_files(subject_commit, tc, args.git_repo)
            finding("TEST_COMMIT_DIFFERS_FROM_SUBJECT", "test evidence belongs to a different commit than the measured candidate; the verifier will report COMMIT_MISMATCH",
                    testCommit=tc, subjectCommit=subject_commit, filesDifferingBetweenThem=files if files is None else files[:30], fileCount=None if files is None else len(files))
    for check in REQUIRED_CHECKS:
        if check in checks_seen:
            claims.append({"type": "check", "name": check, "status": "PASS" if checks_seen[check][1] else "FAIL", "evidenceId": checks_seen[check][0]})
        else:
            claims.append({"type": "check", "name": check, "status": "NOT_RUN"})
            finding("CHECK_NOT_RUN", "no evidence that this required check was run in this group", check=check)

    # 7. performance claims from the project's own report, recomputed from raw data
    report_claims, skipped_sections, _ = ([], [], None)
    if cfg["report"]:
        report_claims, skipped_sections, _ = parse_report(decode(manifest_check(cfg["report"])))
    groups = {"baseline": (base, base_run_id, baseline_commit, "baseline"), "control": (ctrl_runs, ctrl_run_id, control_commit, "baseline"), "candidate": (cand, run_id, subject_commit, "current")}
    cache, seq = {}, 0
    min_samples = args.min_samples
    verdict_checked = 0
    for c in report_claims:
        key = (c["mode"], int(c["w"]), int(c["r"]), c["metric"])
        _, ctrl_name, cand_name = SECTIONS[c["section"]]
        if c["metric"] not in SUPPORTED:
            unsupported.append({"claim": "%s-W%sxR%s %s" % (c["mode"], c["w"], c["r"], c["metric"]), "reason": "metric needs data the importer does not read (e.g. segment timings)"})
            continue
        ctrl_vals = cell_samples(groups[ctrl_name][0], *key)
        cand_vals = cell_samples(groups[cand_name][0], *key)
        if int(c["cn"]) != len(ctrl_vals) or int(c["kn"]) != len(cand_vals):
            finding("SAMPLE_COUNT_MISMATCH", "the report's n differs from the raw data", cell="%s-W%sxR%s" % key[:3], metric=c["metric"], report=[c["cn"], c["kn"]], raw=[len(ctrl_vals), len(cand_vals)])
        if len(ctrl_vals) < min_samples or len(cand_vals) < min_samples:
            unsupported.append({"claim": "%s-W%sxR%s %s (%s)" % (c["mode"], c["w"], c["r"], c["metric"], ctrl_name),
                                "reason": "fewer than %d samples on a side (n=%d vs %d); not verifiable under the profile's minSamples" % (min_samples, len(ctrl_vals), len(cand_vals))})
            continue
        if ctrl_name == "control" and not control_commit:
            unsupported.append({"claim": "control section", "reason": "control commit could not be resolved"})
            continue
        ids = {}
        for side, vals in (("ctrl", ctrl_vals), ("cand", cand_vals)):
            gname = ctrl_name if side == "ctrl" else cand_name
            ck = (gname, key)
            if ck not in cache:
                seq += 1
                _, rid, commit, role = groups[gname]
                doc = {"schemaVersion": "ah.measurements.v1", "runId": rid, "commitSha": commit, "metric": c["metric"], "unit": "unit",
                       "direction": "lower_is_better" if c["metric"] in LOWER else "higher_is_better", "samples": vals}
                eid = "m%03d-%s-%s-W%sxR%s-%s" % (seq, gname, c["mode"], c["w"], c["r"], c["metric"])
                cache[ck] = out.register_derived(eid, "measurements", "derived/%s.json" % eid, jdump(doc), role=role,
                                                 origin=None if role == "current" else {"runId": rid, "commitSha": commit})
            ids[side] = cache[ck]
        claims.append({"type": "measurement_summary", "evidenceId": ids["ctrl"], "min": float(c["cmin"]), "max": float(c["cmax"]), "median": float(c["cm"])})
        claims.append({"type": "measurement_summary", "evidenceId": ids["cand"], "min": float(c["kmin"]), "max": float(c["kmax"]), "median": float(c["km"])})
        claims.append({"type": "change", "baselineEvidenceId": ids["ctrl"], "candidateEvidenceId": ids["cand"], "claimedChangePercent": int(c["pct"])})
        v = verdict(ctrl_vals, cand_vals, c["metric"])
        verdict_checked += 1
        if v and v["verdict"] != c["verdict"]:
            finding("VERDICT_MISMATCH", "the project's improvement rule gives a different verdict from the report's text", cell="%s-W%sxR%s" % key[:3],
                    metric=c["metric"], report=c["verdict"], recomputed=v["verdict"])
        if v and abs(round(v["noise"] * 100) - int(c["noise"])) > 0:
            finding("NOISE_MISMATCH", "reported control noise differs from the raw data", cell="%s-W%sxR%s" % key[:3], metric=c["metric"], report=int(c["noise"]), recomputed=round(v["noise"] * 100))

    # 8. run facts and the outcome claim
    rcs = [rc for f in outputs.values() for rc in f["harness_rc"] + f["run_rc"]]
    stamps = [start_and_end_ts(r["text"]) for r in runs.values()]
    lows = [s[0] for s in stamps if s[0]]
    highs = [s[1] for s in stamps if s[1]]
    exit_code = max(rcs) if rcs else None
    report_integrity_ok = not nfail and not dirty and exit_code == 0
    claims.insert(0, {"type": "outcome", "status": "PASS" if report_integrity_ok else "FAIL"})
    bundle = {
        "schemaVersion": "ah.evidence.v1", "runId": run_id, "taskId": run_id, "projectId": "peephole", "commitSha": subject_commit,
        "run": {"status": "COMPLETED", "exitCode": exit_code, "startedAt": iso(min(lows)) if lows else "1970-01-01T00:00:00Z",
                "finishedAt": iso(max(highs)) if highs else "1970-01-01T00:00:00Z"},
        "evidence": out.entries, "claims": claims,
    }
    with open(os.path.join(out.root, "bundle.json"), "wb") as handle:
        handle.write(jdump(bundle))
    report = {
        "group": args.group, "mode": "AUDIT of past evidence (not a new run)", "runId": run_id, "subjectCommit": subject_commit, "subjectShort": subject_short,
        "baselineCommit": baseline_commit, "controlCommit": control_commit, "harnessExitCodes": sorted(set(rcs)),
        "commitsSeenInOutputs": {rel: {"ref": f["ref"], "product": f["product"], "git": f["git_boot"]} for rel, f in outputs.items()},
        "counts": {"evidenceEntries": len(out.entries), "claims": len(claims), "perfClaimsImported": sum(1 for c in claims if c["type"] == "change"),
                   "verdictsRecomputed": verdict_checked, "unsupportedClaims": len(unsupported), "candidateJobs": len(cand_jobs["jobs"]), "candidateFailedJobs": nfail},
        "findings": findings, "unsupported": unsupported, "skippedReportSections": skipped_sections,
        "policyNote": "the verification policy is the one in profiles/peephole/profile.json; the importer never changes it",
    }
    with open(os.path.join(out.root, "import-report.json"), "wb") as handle:
        handle.write(jdump(report))
    return report


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence-root", required=True, help="directory holding the Peephole evidence groups (opened read-only)")
    p.add_argument("--group", choices=sorted(GROUPS), required=True)
    p.add_argument("--out", required=True, help="new directory, outside the evidence root")
    p.add_argument("--git-repo", help="read-only git source to expand short commit ids: a path or wsl:<distro>:<path>")
    p.add_argument("--commit", help="full commit of the audited candidate (instead of --git-repo)")
    p.add_argument("--baseline-commit", help="full commit of the accepted baseline (instead of --git-repo)")
    p.add_argument("--min-samples", type=int, default=3, help="must equal the profile policy minSamples")
    args = p.parse_args(argv)
    report = build(args)
    sys.stdout.write(json.dumps({k: report[k] for k in ("group", "mode", "runId", "subjectCommit", "counts")}, indent=2) + "\n")
    sys.stdout.write("findings: %d, unsupported: %d (details in import-report.json)\n" % (len(report["findings"]), len(report["unsupported"])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
