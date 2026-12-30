import copy
import json
import os
import shutil
import sys
import tempfile
import unittest

import builders as b
import peephole_fixture as fx
from agent_harness import evidence, jsonutil, profile as prof
from agent_harness.jsonutil import InputError

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PROFILE_PATH = os.path.join(REPO, "profiles", "peephole", "profile.json")
sys.path.insert(0, os.path.join(REPO, "profiles", "peephole"))
import audit  # noqa: E402
import importer  # noqa: E402


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def dump_profile(profile, path):
    from decimal import Decimal
    with open(path, "w") as handle:
        json.dump(profile, handle, default=lambda o: float(o) if isinstance(o, Decimal) else str(o))


def load_profile():
    return prof.validate_profile(jsonutil.loads(read(PROFILE_PATH)))


class ProfileTests(unittest.TestCase):
    def test_shipped_peephole_profile_is_valid_but_a_draft(self):
        profile = load_profile()
        self.assertEqual(profile["status"], "DRAFT")
        policy, digest = prof.effective_policy(profile)
        self.assertEqual(len(digest), 64)
        self.assertEqual(prof.profile_digest(profile), prof.profile_digest(load_profile()))

    def test_digest_changes_with_any_content(self):
        profile = load_profile()
        other = copy.deepcopy(profile)
        other["evidence"]["policy"]["passRequiresMinPassedTests"] = 0
        self.assertNotEqual(prof.profile_digest(profile), prof.profile_digest(other))
        self.assertNotEqual(prof.effective_policy(profile)[1], prof.effective_policy(other)[1])

    def test_the_input_device_approval_action_is_known_and_an_invented_one_is_still_refused(self):
        profile = load_profile()
        ok = copy.deepcopy(profile)
        ok["approvals"]["required"].append({"action": "input_device_control", "reason": "UI verification must not drive the real mouse or keyboard"})
        self.assertEqual(prof.validate_profile(ok)["approvals"]["required"][-1]["action"], "input_device_control")
        bad = copy.deepcopy(profile)
        bad["approvals"]["required"].append({"action": "input_device_controls", "reason": "x"})
        with self.assertRaises(InputError):
            prof.validate_profile(bad)

    def test_validation_errors(self):
        base = load_profile()

        def mutate(fn):
            p = copy.deepcopy(base)
            fn(p)
            return p
        bad = {
            "unknown key": mutate(lambda p: p.update(extra=1)),
            "bad status": mutate(lambda p: p.update(status="DONE")),
            "no protected globs": mutate(lambda p: p["protected"].update(globs=[])),
            "implementer overlaps protected": mutate(lambda p: p["roles"]["implementer"].update(write=["tests/**"])),
            "reviewer may write": mutate(lambda p: p["roles"]["reviewer"].update(write=["src/*"])),
            "implementer without scope": mutate(lambda p: p["roles"]["implementer"].update(write=[])),
            "escaping glob": mutate(lambda p: p["roles"]["implementer"].update(write=["../x"])),
            "kinds differ from policy": mutate(lambda p: p["evidence"].update(requiredKinds=["test-results"])),
            "checks differ from policy": mutate(lambda p: p["evidence"].update(requiredChecks=["lint"])),
            "bad policy": mutate(lambda p: p["evidence"]["policy"].update(bogus=1)),
            "unknown approval action": mutate(lambda p: p["approvals"]["required"].append({"action": "rm_rf", "reason": "x"})),
            "negative limit": mutate(lambda p: p["resourceLimits"].update(maxPsiCpu=-1)),
            "missing role": mutate(lambda p: p["roles"].pop("reporter")),
        }
        for label, profile in bad.items():
            with self.subTest(label):
                with self.assertRaises(InputError):
                    prof.validate_profile(profile)

    def test_glob_overlap(self):
        self.assertTrue(prof.patterns_may_overlap("tests/**", "tests/baselines/**"))
        self.assertTrue(prof.patterns_may_overlap("**", "evidence/**"))
        self.assertTrue(prof.patterns_may_overlap("src/*", "src/a.py"))
        self.assertFalse(prof.patterns_may_overlap("tests/*.test.ts", "tests/baselines/**"))
        self.assertFalse(prof.patterns_may_overlap("services/**", "evidence/**"))

    def approved(self):
        profile = load_profile()
        profile["status"] = "APPROVED"
        return profile

    def spec(self, profile, **over):
        _, digest = prof.effective_policy(profile)
        spec = {"verify": {"bundle": "bundle.json", "requiredPolicyDigest": digest},
                "steps": {"implement": {"prompt": "x", "writeScope": ["services/**", "core/**"]}}}
        spec.update(over)
        return spec

    def test_check_spec(self):
        profile = self.approved()
        self.assertEqual(prof.check_workflow_spec(profile, self.spec(profile)), [])
        self.assertEqual(prof.check_workflow_spec(load_profile(), self.spec(load_profile())), ["PROFILE_NOT_APPROVED"])
        no_pin = self.spec(profile, verify={"bundle": "bundle.json"})
        self.assertIn("SPEC_DOES_NOT_PIN_THE_PROFILE_POLICY_DIGEST", prof.check_workflow_spec(profile, no_pin))
        weak = self.spec(profile, verify={"bundle": "bundle.json", "requiredPolicyDigest": "a" * 64})
        self.assertIn("SPEC_DOES_NOT_PIN_THE_PROFILE_POLICY_DIGEST", prof.check_workflow_spec(profile, weak))
        wide = self.spec(profile, steps={"implement": {"prompt": "x", "writeScope": ["**"]}})
        problems = prof.check_workflow_spec(profile, wide)
        self.assertTrue(any(p.startswith("WRITE_SCOPE_NOT_IN_PROFILE") for p in problems) and any(p.startswith("WRITE_SCOPE_OVERLAPS_PROTECTED") for p in problems))
        baselines = self.spec(profile, steps={"implement": {"prompt": "x", "writeScope": ["tests/baselines/**"]}})
        self.assertTrue(prof.check_workflow_spec(profile, baselines))
        shell = self.spec(profile, steps={"implement": {"prompt": "x", "writeScope": ["services/**"], "extraTools": ["shell"]}})
        self.assertIn("SHELL_GRANT_REQUIRES_EXPLICIT_PROFILE_SUPPORT", prof.check_workflow_spec(profile, shell))
        self.assertIn("PROFILE_DIGEST_MISMATCH", prof.check_workflow_spec(profile, self.spec(profile), expected_profile_digest="b" * 64))
        self.assertEqual(prof.check_workflow_spec(profile, self.spec(profile), expected_profile_digest=prof.profile_digest(profile)), [])

    def test_check_spec_with_a_checks_section(self):
        profile = self.approved()
        ok = {"checks": {"profile": "/x", "profileDigest": prof.profile_digest(profile), "outputRoot": "/y"},
              "steps": {"implement": {"prompt": "x", "writeScope": ["services/**"]}}}
        self.assertEqual(prof.check_workflow_spec(profile, ok), [])
        bad = dict(ok, checks=dict(ok["checks"], profileDigest="a" * 64))
        self.assertEqual(prof.check_workflow_spec(profile, bad), ["SPEC_DOES_NOT_PIN_THE_PROFILE_DIGEST"])

    def test_policy_export_is_the_same_policy(self):
        import subprocess
        tmp = tempfile.mkdtemp(prefix="ahprof-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        out = os.path.join(tmp, "policy.json")
        ah = os.path.join(REPO, "tools", "ah.py")
        done = subprocess.run([sys.executable, "-I", ah, "profile", "policy", PROFILE_PATH, "--output", out], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        exported = evidence.load_policy(jsonutil.loads(read(out)))
        self.assertEqual(evidence.policy_digest(exported), prof.effective_policy(load_profile())[1])
        self.assertEqual(subprocess.run([sys.executable, "-I", ah, "profile", "validate", PROFILE_PATH], capture_output=True).returncode, 0)
        self.assertEqual(subprocess.run([sys.executable, "-I", ah, "profile", "validate", os.path.join(tmp, "none.json")], capture_output=True).returncode, 2)

    def test_workflow_cli_refuses_a_spec_that_weakens_the_profile(self):
        import subprocess
        tmp = tempfile.mkdtemp(prefix="ahprof-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        project = os.path.join(tmp, "project")
        os.makedirs(project)
        spec = {"schemaVersion": "ah.workflow.v1", "taskId": "t", "runId": "r1", "projectId": "p", "projectRoot": project, "commit": {"sha": "0" * 40, "check": "none"},
                "host": "fake", "steps": {"implement": {"prompt": "x", "writeScope": ["**"]}}, "verify": {"bundle": "bundle.json"}}
        spec_path = os.path.join(tmp, "spec.json")
        with open(spec_path, "w") as handle:
            json.dump(spec, handle)
        approved = self.approved()
        profile_path = os.path.join(tmp, "profile.json")
        dump_profile(approved, profile_path)
        done = subprocess.run([sys.executable, "-I", os.path.join(REPO, "tools", "ah.py"), "workflow", "run", spec_path, "--state-root", os.path.join(tmp, "state"),
                               "--profile", profile_path], capture_output=True, text=True)
        self.assertEqual(done.returncode, 5, done.stderr)
        self.assertIn("refused by the project profile", done.stderr)
        self.assertFalse(os.path.exists(os.path.join(tmp, "state", "r1")))


class ImporterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ahpee-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = os.path.join(self.tmp, "evidence")
        self.repo = os.path.join(self.tmp, "repo")
        self.cand, self.base = fx.build(self.root, self.repo)
        profile = load_profile()
        policy = profile["evidence"]["policy"]
        for key in ("requiredChecks",):
            policy[key] = ["real-gvisor-sandbox", "real-gvisor-adversarial", "real-backend-runtime"]
        profile["evidence"]["requiredChecks"] = policy["requiredChecks"]
        self.profile_path = os.path.join(self.tmp, "profile.json")
        dump_profile(profile, self.profile_path)

    def audit(self, out="out", profile_path=None):
        return audit.audit(self.root, "P2B", os.path.join(self.tmp, out), git_repo=self.repo, profile_path=profile_path or self.profile_path)

    def test_clean_synthetic_evidence_verifies(self):
        before = fx.tree_hashes(self.root)
        report, result, digest = self.audit()
        self.assertEqual(result["status"], "VERIFIED", [c for c in result["checks"] if c["status"] not in ("PASS", "SKIPPED")])
        self.assertEqual(fx.tree_hashes(self.root), before)  # the evidence root was only read
        self.assertEqual(report["counts"]["candidateFailedJobs"], 0)
        self.assertEqual(report["counts"]["verdictsRecomputed"], report["counts"]["perfClaimsImported"])
        self.assertEqual([f["code"] for f in report["findings"] if f["code"] not in ("CHECK_NOT_RUN",)], [])
        self.assertTrue(any("n=2" in u["reason"] or "fewer than 3" in u["reason"] for u in report["unsupported"]))  # same-session control has n=2

    def test_real_profile_policy_reports_unrun_checks_as_insufficient(self):
        report, result, _ = self.audit(profile_path=PROFILE_PATH)
        self.assertEqual(result["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("REQUIRED_CHECK_NOT_RUN", result["failureReasons"])
        self.assertEqual({f["check"] for f in report["findings"] if f["code"] == "CHECK_NOT_RUN"}, {"format", "lint", "typecheck", "unit-tests"})

    def test_refuses_output_inside_the_evidence_root(self):
        with self.assertRaises(SystemExit):
            audit.audit(self.root, "P2B", os.path.join(self.root, "P2B", "audit-out"), git_repo=self.repo, profile_path=self.profile_path)
        self.assertFalse(os.path.exists(os.path.join(self.root, "P2B", "audit-out")))

    def test_defects_in_the_report_text_are_caught(self):
        report_path = os.path.join(self.root, "P2B", "scripts", "p2b-analysis-full.txt")
        text = read(report_path).decode("utf-8")
        import re
        edited = re.sub(r"(instr-W1xR6 makespan_s .*\| )\+\d+%", r"\g<1>+99%", text, count=1)
        self.assertNotEqual(edited, text)
        with open(report_path, "wb") as handle:
            handle.write(edited.encode("utf-8"))
        manifest = os.path.join(self.root, "P2B", "SHA256SUMS")
        import hashlib
        lines = []
        for line in read(manifest).decode().splitlines():
            lines.append(hashlib.sha256(edited.encode("utf-8")).hexdigest() + " *./scripts/p2b-analysis-full.txt" if line.endswith("p2b-analysis-full.txt") else line)
        with open(manifest, "wb") as handle:
            handle.write(("\n".join(lines) + "\n").encode())
        _, result, _ = self.audit()
        self.assertEqual(result["status"], "FAILED")
        self.assertIn("CHANGE_MISMATCH", result["failureReasons"])

    def test_modified_raw_file_without_manifest_update(self):
        tgz = os.path.join(self.root, "P2B", "p2b-logs.tgz")
        data = read(tgz)
        with open(tgz, "wb") as handle:
            handle.write(data[:-6] + bytes([data[-6] ^ 0xFF]) + data[-5:])
        report, _, _ = self.audit()
        self.assertIn("MANIFEST_HASH_MISMATCH", {f["code"] for f in report["findings"]})

    def test_omitted_failed_job_is_caught(self):
        report, result, _ = self.audit()
        bundle = jsonutil.loads(read(os.path.join(self.tmp, "out", "bundle.json")))
        jobs_evidence = next(e for e in bundle["evidence"] if e["id"] == "jobs-candidate")
        path = os.path.join(self.tmp, "out", *jobs_evidence["path"].split("/"))
        doc = json.loads(read(path))
        doc["jobs"][0]["status"] = "failed"
        data = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode()
        with open(path, "wb") as handle:
            handle.write(data)
        import hashlib
        jobs_evidence["sha256"] = hashlib.sha256(data).hexdigest()  # a forger who also fixes the hash; the claim still says 0 failed
        profile = prof.validate_profile(jsonutil.loads(read(self.profile_path)))
        policy, _ = prof.effective_policy(profile)
        result = evidence.verify(bundle, os.path.join(self.tmp, "out"), policy, expect_run_id=bundle["runId"], expect_commit=bundle["commitSha"])
        self.assertEqual(result["status"], "FAILED")
        self.assertTrue({"JOB_COUNT_MISMATCH", "OUTCOME_CONTRADICTED"} <= set(result["failureReasons"]))

    def test_tests_at_another_commit_are_reported(self):
        tests = os.path.join(self.root, "P2B", "scripts", "p2b-real-output.txt")
        text = read(tests).decode().replace("git %s" % self.cand, "git %s" % self.base)
        with open(tests, "wb") as handle:
            handle.write(text.encode())
        import hashlib
        manifest = os.path.join(self.root, "P2B", "SHA256SUMS")
        lines = [hashlib.sha256(text.encode()).hexdigest() + " *./scripts/p2b-real-output.txt" if l.endswith("p2b-real-output.txt") else l for l in read(manifest).decode().splitlines()]
        with open(manifest, "wb") as handle:
            handle.write(("\n".join(lines) + "\n").encode())
        report, result, _ = self.audit()
        self.assertIn("TEST_COMMIT_DIFFERS_FROM_SUBJECT", {f["code"] for f in report["findings"]})
        self.assertIn("COMMIT_MISMATCH", result["failureReasons"])  # strict policy: the verifier does not accept mixed commits
        self.assertNotEqual(result["status"], "VERIFIED")

    def test_report_parser_and_verdict_rule(self):
        line = ("instr-W1xR6 makespan_s             ctrl 100.5 [100.3..110.0] n=3 (noise 10%) | cand 65.5 [64.8..72.6] n=3 | +35% | IMPROVED")
        claims, skipped, _ = importer.parse_report("=== A1 (cp -a only) vs ACCEPTED P1 BASELINE (x) ===\n" + line + "\n=== other ===\n" + line)
        self.assertEqual(len(claims), 1)
        self.assertEqual((claims[0]["cm"], claims[0]["kn"], claims[0]["pct"], claims[0]["verdict"]), ("100.5", "3", "+35", "IMPROVED"))
        self.assertEqual(skipped, ["other"])
        v = importer.verdict([100, 101, 110], [60, 61, 62], "makespan_s")
        self.assertEqual(v["verdict"], "IMPROVED")
        self.assertEqual(importer.verdict([100, 101, 110], [100, 101, 102], "makespan_s")["verdict"], "NOT DISTINGUISHABLE")
        self.assertEqual(importer.verdict([100, 101, 110], [120, 121, 130], "makespan_s")["verdict"], "WORSE")
        self.assertIsNone(importer.verdict([1], [2, 3], "makespan_s"))
        self.assertEqual(importer.verdict([100, 200, 300], [10, 11, 12], "makespan_s")["verdict"], "UNCONFIRMED (noisy control)")

    def test_test_transcript_parser(self):
        text = ("############ G1-x (tests/a.test.ts)\nrc=0 (7s) [124=timeout]\n Test Files  1 passed (1)\n      Tests  15 passed (15)\n"
                "############ G9-y (tests/b.test.ts)\nrc=1 (3s)\n      Tests  2 failed | 1 skipped | 3 passed (6)\n"
                "############ M12 (setup only)\nbuild-rootfs rc=0 (1s)\n")
        sections = importer.parse_tests(text)
        self.assertEqual(sections[0]["counts"], {"passed": 15, "failed": 0, "skipped": 0, "total": 15})
        self.assertEqual((sections[1]["rc"], sections[1]["counts"]["failed"], sections[1]["counts"]["skipped"], sections[1]["counts"]["passed"]), (1, 2, 1, 3))
        self.assertIsNone(sections[2]["counts"])

    def test_decoding_of_windows_powershell_output(self):
        self.assertEqual(importer.decode("harness rc=0".encode("utf-16")), "harness rc=0")
        self.assertEqual(importer.decode(b"\xef\xbb\xbfabc"), "abc")


if __name__ == "__main__":
    unittest.main()
