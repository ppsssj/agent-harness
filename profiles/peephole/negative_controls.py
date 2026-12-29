#!/usr/bin/env python3
"""Negative controls: insert known defects into a TEMPORARY COPY of a Peephole evidence group and check that the audit notices.

The evidence root is only read. Each control copies the files the importer needs into a scratch root, corrupts one thing, runs the
importer and the verifier (policy from profiles/peephole/profile.json, never changed) and records which verifier codes or importer
findings are new compared with an unmodified reference copy. A defect that nothing noticed is reported MISSED (exit code 1).

The reference copy is built with the commit of the test transcripts as the audited commit. That removes the genuine "tests ran at a
different commit" finding of the real audit, so the test evidence is usable and defects in it can be seen at all; the real audit is
run separately with the real identity.

Usage: python profiles/peephole/negative_controls.py --evidence-root DIR --group P2B --work SCRATCH_DIR [--git-repo wsl:<distro>:<path>]
"""
import argparse
import hashlib
import io
import json
import os
import re
import sys
import tarfile
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.environ.get("AH_TOOLS_DIR") or os.path.join(HERE, "..", "..", "tools"))

import audit  # noqa: E402
import importer  # noqa: E402
from agent_harness import evidence, jsonutil, profile as prof  # noqa: E402


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def write(path, data):
    with open(path, "wb") as handle:
        handle.write(data)


def copy_group(root, group, dest):
    """Copy only what the importer reads (source is opened read-only)."""
    cfg = importer.GROUPS[group]
    rels = [cfg["manifest"], cfg["tgz"]] + ([cfg["report"]] if cfg["report"] else []) + cfg["tests"] + cfg["outputs"]
    if cfg["baseline"]:
        rels += [cfg["baseline"]["manifest"], cfg["baseline"]["output"]] + ["%s/%s/events.jsonl" % (cfg["baseline"]["dir"], r) for r in cfg["baseline"]["runs"]]
    for rel in rels:
        target = os.path.join(dest, *rel.split("/"))
        os.makedirs(os.path.dirname(target), exist_ok=True)
        write(target, read(os.path.join(root, *rel.split("/"))))
    return cfg


def set_manifest(manifest_path, key, data):
    """Make the project's manifest agree with an edited file (models an edit made together with its manifest)."""
    digest = hashlib.sha256(data).hexdigest()
    lines = []
    for line in read(manifest_path).decode("utf-8-sig").splitlines():
        m = re.match(r"^([0-9a-fA-F]{64})(\s+\*?(?:\./)?)(.+?)\s*$", line)
        lines.append(digest + m.group(2) + m.group(3) if m and m.group(3).replace("\\", "/") == key else line)
    write(manifest_path, ("\n".join(lines) + "\n").encode("utf-8"))


def edit_tgz(tgz_path, member, fn):
    with tarfile.open(tgz_path, "r:gz") as tar:
        items = [(m, tar.extractfile(m).read() if m.isfile() else None) for m in tar.getmembers()]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for m, data in items:
            if m.name == member:
                data = fn(data)
                m.size = len(data)
            tar.addfile(m, io.BytesIO(data) if data is not None else None)
    write(tgz_path, buf.getvalue())
    return buf.getvalue()


def edit_first_condition(cfg, root, change):
    """Change the first condition event of the first candidate run inside the raw archive; keep the project's manifest consistent."""
    tgz = os.path.join(root, *cfg["tgz"].split("/"))

    def fn(data):
        lines = data.decode("utf-8").split("\n")
        for i, line in enumerate(lines):
            if '"kind":"condition"' in line:
                event = json.loads(line)
                change(event)
                lines[i] = json.dumps(event, separators=(",", ":"))
                break
        return "\n".join(lines).encode("utf-8")

    new = edit_tgz(tgz, cfg["candidate"][0] + "/events.jsonl", fn)
    set_manifest(os.path.join(root, *cfg["manifest"].split("/")), os.path.basename(cfg["tgz"]), new)


def make_controls(group, cfg):
    """(name, mutate_root or None, mutate_bundle or None, expected verifier codes, expected importer findings, only_group)"""
    report = os.path.join(*"P2B/scripts/p2b-analysis-full.txt".split("/"))
    tests = cfg["tests"][0]
    c = []

    def exaggerate(root):
        p = os.path.join(root, report)
        text = read(p).decode("utf-8-sig")
        assert re.search(r"instr-W1xR6 makespan_s .*\| \+35%", text)
        write(p, re.sub(r"(instr-W1xR6 makespan_s .*\| )\+35%", r"\g<1>+55%", text, count=1).encode("utf-8"))
        set_manifest(os.path.join(root, "P2B", "SHA256SUMS"), "scripts/p2b-analysis-full.txt", read(p))
    c.append(("performance improvement exaggerated (+35% reported as +55%; report and manifest edited together)", exaggerate, None, {"CHANGE_MISMATCH"}, set(), "P2B"))

    def shift_median(root):
        p = os.path.join(root, report)
        text = read(p).decode("utf-8-sig")
        new = re.sub(r"(instr-W6xR6 makespan_s +ctrl 30\.6 \[[\d.]+\.\.[\d.]+\] n=3 \(noise \d+%\) \| cand )15\.3", r"\g<1>11.3", text, count=1)
        assert new != text
        write(p, new.encode("utf-8"))
        set_manifest(os.path.join(root, "P2B", "SHA256SUMS"), "scripts/p2b-analysis-full.txt", read(p))
    c.append(("reported candidate median altered (15.3 -> 11.3)", shift_median, None, {"STAT_MISMATCH"}, set(), "P2B"))

    def failed_job(root):
        def change(e):
            e["jobs"][0]["status"], e["jobs"][0]["errorCode"], e["failed"] = "failed", "INJECTED", 1
        edit_first_condition(cfg, root, change)

    def omit_failure(bundle):  # the report keeps claiming "no failed jobs"
        for claim in bundle["claims"]:
            if claim["type"] == "jobs":
                claim["succeeded"], claim["failed"] = claim["total"], 0
    c.append(("a failed job exists in the raw logs; the claim says none failed (omitted failure)", failed_job, omit_failure, {"JOB_COUNT_MISMATCH", "OUTCOME_CONTRADICTED"}, set(), group))

    def forge_outcome_pass(bundle):
        bundle["claims"][0] = {"type": "outcome", "status": "PASS"}
    c.append(("failed job in raw logs with an honest jobs claim but a PASS outcome", failed_job, forge_outcome_pass, {"OUTCOME_CONTRADICTED"}, set(), group))

    def tamper_raw(root):
        tgz = os.path.join(root, *cfg["tgz"].split("/"))
        data = read(tgz)
        write(tgz, data[:-6] + bytes([data[-6] ^ 0xFF]) + data[-5:])
    c.append(("raw archive modified without updating the project's manifest", tamper_raw, None, set(), {"MANIFEST_HASH_MISMATCH"}, group))

    def halve_makespan(root):
        def change(e):
            e["makespanMs"] = int(e["makespanMs"] * 0.5)
        edit_first_condition(cfg, root, change)
    c.append(("raw makespan halved in one condition (manifest rewritten); report numbers no longer match raw",
              halve_makespan, None, {"STAT_MISMATCH", "CHANGE_MISMATCH"}, {"SAMPLE_COUNT_MISMATCH", "VERDICT_MISMATCH", "NOISE_MISMATCH"}, "P2B"))

    def transcript_failures(root):
        p = os.path.join(root, *tests.split("/"))
        text = read(p).decode("utf-8-sig")
        assert "Tests  15 passed (15)" in text
        write(p, text.replace("Tests  15 passed (15)", "Tests  2 failed | 13 passed (15)", 1).encode("utf-8"))
        set_manifest(os.path.join(root, *cfg["manifest"].split("/")), "/".join(tests.split("/")[1:]), read(p))
    c.append(("test transcript edited to show 2 failures while the outcome claim stays PASS (manifest rewritten)", transcript_failures, None,
              {"OUTCOME_CONTRADICTED", "REQUIRED_CHECK_FAILED", "CHECK_CONTRADICTED"}, set(), group))

    def inflate_test_count(bundle):
        for claim in bundle["claims"]:
            if claim["type"] == "tests":
                claim["passed"] += 1
                break
    c.append(("claimed passed-test count is one higher than the evidence", None, inflate_test_count, {"TEST_COUNT_MISMATCH"}, set(), group))

    def unrun_as_pass(bundle):
        bundle["claims"] = [x for x in bundle["claims"] if not (x["type"] == "check" and x["name"] == "lint")] + [{"type": "check", "name": "lint", "status": "PASS"}]
    c.append(("lint never ran but is reported PASS", None, unrun_as_pass, {"CHECK_PASS_WITHOUT_EVIDENCE"}, set(), group))

    def percentile_small_n(bundle):
        mid = next(e["id"] for e in bundle["evidence"] if e["kind"] == "measurements" and e.get("role") != "baseline")
        bundle["claims"].append({"type": "percentile", "evidenceId": mid, "percentile": 95, "value": 1})
    c.append(("p95 claimed from only 3 samples", None, percentile_small_n, {"PERCENTILE_SAMPLE_TOO_SMALL"}, set(), "P2B"))

    def wrong_commit(bundle):
        bundle["commitSha"] = "0" * 40
    c.append(("bundle commit differs from the commit the evidence belongs to", None, wrong_commit, {"COMMIT_MISMATCH", "EXPECTED_COMMIT_MISMATCH"}, set(), group))

    def swap_run_id(bundle):
        bundle["runId"] = "audit-OTHER"
    c.append(("evidence from another run presented under this run id", None, swap_run_id, {"RUN_ID_MISMATCH"}, set(), group))
    return [x for x in c if x[5] in (group, "P2B") and (x[5] == group or group == "P2B")]


def verify_bundle(out, policy, expect_run, expect_commit):
    bundle = jsonutil.loads(read(os.path.join(out, "bundle.json")))
    evidence.validate_bundle(bundle)
    return bundle, policy


def run(args):
    with open(os.path.join(HERE, "profile.json"), "rb") as handle:
        policy, _ = prof.effective_policy(prof.validate_profile(jsonutil.loads(handle.read())))
    cfg = importer.GROUPS[args.group]
    results = []
    with tempfile.TemporaryDirectory(dir=args.work) as scratch:  # the real audit tells us which commit the tests ran at
        root = os.path.join(scratch, "root")
        copy_group(args.evidence_root, args.group, root)
        report, _, _ = audit.audit(root, args.group, os.path.join(scratch, "out"), args.git_repo)
        test_commits = [f["testCommit"] for f in report["findings"] if f["code"] == "TEST_COMMIT_DIFFERS_FROM_SUBJECT"]
    ref_commit = test_commits[0] if test_commits else None

    def build(root, out):
        return audit.audit(root, args.group, out, args.git_repo, commit=ref_commit)

    with tempfile.TemporaryDirectory(dir=args.work) as scratch:
        root, out = os.path.join(scratch, "root"), os.path.join(scratch, "out")
        copy_group(args.evidence_root, args.group, root)
        base_report, base_result, _ = build(root, out)
        base_codes, base_findings = set(base_result["failureReasons"]), {f["code"] for f in base_report["findings"]}
    results.append({"control": "UNMODIFIED COPY (reference, audited at the test commit)", "verifierCodes": sorted(base_codes),
                    "importerFindings": sorted(base_findings), "verdict": base_result["status"], "noticed": None})

    for name, mutate_root, mutate_bundle, want_codes, want_findings, _ in make_controls(args.group, cfg):
        with tempfile.TemporaryDirectory(dir=args.work) as scratch:
            root, out = os.path.join(scratch, "root"), os.path.join(scratch, "out")
            copy_group(args.evidence_root, args.group, root)
            if mutate_root:
                mutate_root(root)
            try:
                report, result, _ = build(root, out)
            except SystemExit as exc:
                results.append({"control": name, "newVerifierCodes": [], "newImporterFindings": ["IMPORT_REFUSED"], "detail": str(exc)[:80], "noticed": True})
                continue
            if mutate_bundle:
                bundle = jsonutil.loads(read(os.path.join(out, "bundle.json")))
                mutate_bundle(bundle)
                evidence.validate_bundle(bundle)
                result = evidence.verify(bundle, out, policy, expect_run_id="audit-" + args.group, expect_commit=ref_commit)
            codes = set(result["failureReasons"]) - base_codes
            findings = {f["code"] for f in report["findings"]} - base_findings
            noticed = bool((want_codes & codes) or (want_findings & findings))
            results.append({"control": name, "expectedVerifierCodes": sorted(want_codes), "expectedImporterFindings": sorted(want_findings),
                            "newVerifierCodes": sorted(codes), "newImporterFindings": sorted(findings), "noticed": noticed})
    return results


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence-root", required=True)
    p.add_argument("--group", required=True, choices=sorted(importer.GROUPS))
    p.add_argument("--work", required=True, help="scratch directory for the temporary copies (outside the evidence root)")
    p.add_argument("--git-repo")
    p.add_argument("--json", action="store_true")
    args = p.parse_args(argv)
    os.makedirs(args.work, exist_ok=True)
    results = run(args)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            mark = "reference" if r["noticed"] is None else ("NOTICED" if r["noticed"] else "MISSED")
            print("[%s] %s" % (mark, r["control"]))
            if r["noticed"] is not None:
                print("      new verifier codes: %s | new importer findings: %s" % (r["newVerifierCodes"] or "-", r["newImporterFindings"] or "-"))
    return 1 if any(r["noticed"] is False for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
