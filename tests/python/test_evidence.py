import copy
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import builders as b
from agent_harness import evidence, jsonutil
from agent_harness.jsonutil import InputError


NO_TEST_EVIDENCE_POLICY = {"schemaVersion": "ah.policy.v1", "passRequiresEvidenceKinds": []}


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ah02-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.root = os.path.join(self.tmp, "case")

    def good(self, **kw):
        return b.good_case(self.root, **kw)

    def verify(self, case, policy=None, **kw):
        path = case.save()
        bundle = jsonutil.loads(read_bytes(path))
        evidence.validate_bundle(bundle)
        return evidence.verify(bundle, case.root, evidence.load_policy(policy), **kw)

    def assertStatus(self, result, status, code=None):
        self.assertEqual(result["status"], status, result["checks"])
        if code:
            self.assertIn(code, result["failureReasons"])

    def invalid(self, case):
        path = case.save()
        with open(path, "rb") as handle:
            bundle = jsonutil.loads(handle.read())
        with self.assertRaises(InputError):
            evidence.validate_bundle(bundle)


class PositiveTests(Base):
    def test_verified_and_recomputed_values(self):
        result = self.verify(self.good())
        self.assertStatus(result, "VERIFIED")
        self.assertEqual(result["exitCode"], 0)
        change = result["recomputed"]["changes"][0]
        self.assertEqual((change["baselineMedian"], change["candidateMedian"], change["changePercent"]), ("100", "80", "20"))
        stats = result["recomputed"]["measurements"]["candidate"]
        self.assertEqual((stats["min"], stats["median"], stats["max"]), ("78", "80", "82"))
        self.assertTrue(any(c["code"] == "EXPECTED_IDENTITY_NOT_SUPPLIED" for c in result["checks"]))

    def test_expected_identity_match(self):
        result = self.verify(self.good(), expect_run_id=b.RUN, expect_commit=b.COMMIT)
        self.assertStatus(result, "VERIFIED")
        self.assertFalse(result["warnings"])

    def test_regression_is_negative_and_even_median_exact(self):
        case = self.good(cand=[120, 130, 110, 140], claimed_change=-20)  # even count median (120+130)/2=125 -> -25
        result = self.verify(case)
        self.assertStatus(result, "FAILED", "CHANGE_MISMATCH")
        self.assertEqual(result["recomputed"]["changes"][0]["changePercent"], "-25")

    def test_higher_is_better_and_rounding_half_up(self):
        case = b.Case(self.root)
        case.add("baseline", "measurements", "b.json", b.measurements_content([3, 3, 3], b.BASE_RUN, b.BASE_COMMIT, direction="higher_is_better"),
                 role="baseline", origin={"runId": b.BASE_RUN, "commitSha": b.BASE_COMMIT})
        case.add("candidate", "measurements", "c.json", b.measurements_content([4, 4, 4], direction="higher_is_better"))
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"},
                                 {"type": "change", "baselineEvidenceId": "baseline", "candidateEvidenceId": "candidate", "claimedChangePercent": 33.33}]
        result = self.verify(case, NO_TEST_EVIDENCE_POLICY)
        self.assertStatus(result, "VERIFIED")
        self.assertEqual(result["recomputed"]["changes"][0]["changePercent"], "33.33")

    def test_no_binary_float_error(self):
        case = b.Case(self.root)
        case.add("m", "measurements", "m.json", b.dumps(b.measurements_content([0, 0, 0])).replace(b"0,\n    0,\n    0", b"0.1,\n    0.2,\n    0.3"), raw=True)
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"},
                                 {"type": "measurement_summary", "evidenceId": "m", "min": 0.1, "max": 0.3, "median": 0.2}]
        self.assertStatus(self.verify(case, NO_TEST_EVIDENCE_POLICY), "VERIFIED")

    def test_fail_outcome_claim_is_conservative(self):
        case = self.good(passed=9, failed=1, outcome="FAIL")
        self.assertStatus(self.verify(case), "VERIFIED")


class NegativeEvidenceTests(Base):
    def test_failed_tests_but_pass_report(self):
        self.assertStatus(self.verify(self.good(passed=9, failed=1)), "FAILED", "OUTCOME_CONTRADICTED")

    def test_false_test_aggregate(self):
        case = self.good()
        case.bundle["claims"][1].update(passed=12)
        self.assertStatus(self.verify(case), "FAILED", "TEST_COUNT_MISMATCH")

    def test_missing_test_counts_is_invalid_input(self):
        case = self.good()
        del case.bundle["claims"][1]["skipped"]
        self.invalid(case)

    def test_nonzero_exit_but_pass(self):
        case = self.good()
        case.bundle["run"]["exitCode"] = 1
        self.assertStatus(self.verify(case), "FAILED", "OUTCOME_CONTRADICTED")

    def test_missing_exit_code_is_insufficient(self):
        case = self.good()
        case.bundle["run"]["exitCode"] = None
        result = self.verify(case)
        self.assertStatus(result, "INSUFFICIENT_EVIDENCE", "EXIT_CODE_MISSING")
        self.assertEqual(result["exitCode"], 3)

    def test_interrupted_run(self):
        case = self.good(outcome="FAIL")
        case.bundle["run"].update(status="INTERRUPTED", exitCode=None)
        result = self.verify(case)
        self.assertStatus(result, "INTERRUPTED", "RUN_INTERRUPTED")
        self.assertEqual(result["exitCode"], 4)

    def test_interrupted_with_contradicted_pass_is_failed(self):
        case = self.good()
        case.bundle["run"].update(status="INTERRUPTED")
        self.assertStatus(self.verify(case), "FAILED", "OUTCOME_CONTRADICTED")

    def test_evidence_from_other_run(self):
        case = self.good()
        case.add("extra", "test-results", "evidence/other.json", b.tests_content(run="run-9999"))
        self.assertStatus(self.verify(case), "FAILED", "RUN_ID_MISMATCH")

    def test_evidence_from_other_commit(self):
        case = self.good()
        case.add("extra", "test-results", "evidence/other.json", b.tests_content(commit=b.OTHER_COMMIT))
        self.assertStatus(self.verify(case), "FAILED", "COMMIT_MISMATCH")

    def test_stale_baseline_identity_must_match_declared_origin(self):
        case = self.good()
        case.entry("baseline")["origin"]["runId"] = "run-5555"
        self.assertStatus(self.verify(case), "FAILED", "RUN_ID_MISMATCH")

    def test_expected_identity_mismatch(self):
        result = self.verify(self.good(), expect_run_id="run-other", expect_commit=b.OTHER_COMMIT)
        self.assertStatus(result, "FAILED")
        self.assertTrue({"EXPECTED_RUN_ID_MISMATCH", "EXPECTED_COMMIT_MISMATCH"} <= set(result["failureReasons"]))

    def test_duplicate_registration(self):
        case = self.good()
        case.bundle["evidence"].append(copy.deepcopy(case.entry("tests")))
        self.assertStatus(self.verify(case), "FAILED", "DUPLICATE_EVIDENCE_ID")

    def test_same_file_two_ids_and_case_variants(self):
        case = self.good()
        entry = copy.deepcopy(case.entry("tests"))
        entry["id"] = "tests-again"
        entry["path"] = "EVIDENCE\\Tests.json"
        case.bundle["evidence"].append(entry)
        self.assertStatus(self.verify(case), "FAILED", "DUPLICATE_EVIDENCE_PATH")

    def test_identical_content_as_baseline_and_candidate(self):
        case = self.good()
        case.add("copy", "measurements", "evidence/copy.json", b.measurements_content(b.CAND_SAMPLES))
        case.add("copy2", "measurements", "evidence/copy2.json", b.measurements_content(b.CAND_SAMPLES))
        self.assertStatus(self.verify(case), "FAILED", "DUPLICATE_EVIDENCE_CONTENT")

    def test_empty_logs_are_not_duplicates_but_identical_content_still_is(self):
        case = self.good()
        case.add("quiet-a", "log", "evidence/quiet-a.log", b"", raw=True)
        case.add("quiet-b", "log", "evidence/quiet-b.log", b"", raw=True)
        self.assertStatus(self.verify(case), "VERIFIED")
        case.add("same-a", "log", "evidence/same-a.log", b"identical output", raw=True)
        case.add("same-b", "log", "evidence/same-b.log", b"identical output", raw=True)
        self.assertStatus(self.verify(case), "FAILED", "DUPLICATE_EVIDENCE_CONTENT")

    def test_raw_data_disagrees_with_report(self):
        case = self.good()
        case.bundle["claims"][2]["median"] = 70
        self.assertStatus(self.verify(case), "FAILED", "STAT_MISMATCH")

    def test_inflated_improvement(self):
        self.assertStatus(self.verify(self.good(claimed_change=35)), "FAILED", "CHANGE_MISMATCH")

    def test_change_tolerance_boundary(self):
        self.assertStatus(self.verify(self.good(claimed_change=20.01)), "VERIFIED")
        self.assertStatus(self.verify(self.good(claimed_change=20.02)), "FAILED", "CHANGE_MISMATCH")

    def test_hash_mismatch_detects_modification(self):
        case = self.good()
        case.save()
        with open(os.path.join(self.root, "evidence", "candidate.json"), "ab") as handle:
            handle.write(b"\n")
        self.assertStatus(self.verify(case), "FAILED", "HASH_MISMATCH")

    def test_missing_evidence_file(self):
        case = self.good()
        os.remove(os.path.join(self.root, "evidence", "tests.json"))
        self.assertStatus(self.verify(case), "INSUFFICIENT_EVIDENCE", "EVIDENCE_FILE_MISSING")

    def test_dangling_reference(self):
        case = self.good()
        case.bundle["claims"][1]["evidenceId"] = "nope"
        self.assertStatus(self.verify(case), "INSUFFICIENT_EVIDENCE", "DANGLING_EVIDENCE_REF")

    def test_wrong_kind_reference(self):
        case = self.good()
        case.bundle["claims"][1]["evidenceId"] = "candidate"
        self.assertStatus(self.verify(case), "FAILED", "EVIDENCE_KIND_MISMATCH")

    def test_required_claims_and_kinds_missing(self):
        case = self.good()
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"}]
        result = self.verify(case, b.POLICY_STRICT, expect_run_id=b.RUN, expect_commit=b.COMMIT)
        self.assertStatus(result, "INSUFFICIENT_EVIDENCE", "REQUIRED_CLAIM_MISSING")

    def test_pass_claim_without_any_evidence_is_insufficient(self):
        # AH-02 review finding F1: a bare PASS claim must not be VERIFIED under the default policy
        case = b.Case(self.root)
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"}]
        result = self.verify(case)
        self.assertStatus(result, "INSUFFICIENT_EVIDENCE", "REQUIRED_EVIDENCE_KIND_MISSING")
        self.assertEqual(result["exitCode"], 3)
        self.assertStatus(self.verify(case, NO_TEST_EVIDENCE_POLICY), "VERIFIED")  # explicit opt-out only

    def test_pass_claim_with_empty_or_all_skipped_tests_is_insufficient(self):
        # review finding F3: zero or all-skipped test results are not evidence that anything passed
        for passed, skipped in ((0, 0), (0, 5)):
            with self.subTest(passed=passed, skipped=skipped):
                shutil.rmtree(self.root, ignore_errors=True)
                result = self.verify(self.good(passed=passed, failed=0, skipped=skipped))
                self.assertStatus(result, "INSUFFICIENT_EVIDENCE", "NO_PASSING_TESTS")
        shutil.rmtree(self.root, ignore_errors=True)
        self.assertStatus(self.verify(self.good(passed=1, failed=0, skipped=0)), "VERIFIED")
        shutil.rmtree(self.root, ignore_errors=True)
        self.assertStatus(self.verify(self.good(passed=0, failed=0, skipped=3), {"schemaVersion": "ah.policy.v1", "passRequiresMinPassedTests": 0}), "VERIFIED")

    def test_baseline_test_results_do_not_satisfy_pass(self):
        case = b.Case(self.root)
        case.add("old", "test-results", "old.json", b.tests_content(passed=50, run=b.BASE_RUN, commit=b.BASE_COMMIT), role="baseline",
                 origin={"runId": b.BASE_RUN, "commitSha": b.BASE_COMMIT})
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"}]
        self.assertStatus(self.verify(case), "INSUFFICIENT_EVIDENCE", "REQUIRED_EVIDENCE_KIND_MISSING")

    def test_policy_digest_pins_the_effective_policy(self):
        strict = self.verify(self.good())
        shutil.rmtree(self.root, ignore_errors=True)
        weak = self.verify(self.good(), {"schemaVersion": "ah.policy.v1", "passRequiresEvidenceKinds": [], "passRequiresMinPassedTests": 0})
        self.assertNotEqual(strict["policyDigest"], weak["policyDigest"])
        self.assertEqual(len(strict["policyDigest"]), 64)

    def test_pass_claim_with_only_measurement_evidence_is_insufficient(self):
        case = b.Case(self.root)
        case.add("m", "measurements", "m.json", b.measurements_content([1, 2, 3]))
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"}]
        self.assertStatus(self.verify(case), "INSUFFICIENT_EVIDENCE", "REQUIRED_EVIDENCE_KIND_MISSING")

    def test_pass_claim_with_unusable_test_evidence_is_not_verified(self):
        case = self.good()
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"}]
        with open(os.path.join(self.root, "evidence", "tests.json"), "ab") as handle:
            handle.write(b" ")
        self.assertStatus(self.verify(case), "FAILED", "HASH_MISMATCH")

    def test_no_claims_is_never_verified(self):
        case = self.good()
        case.bundle["claims"] = []
        self.assertStatus(self.verify(case), "INSUFFICIENT_EVIDENCE", "REQUIRED_CLAIM_MISSING")

    def test_identity_required_by_policy(self):
        result = self.verify(self.good(), {"schemaVersion": "ah.policy.v1", "requireExpectedIdentity": True})
        self.assertStatus(result, "INSUFFICIENT_EVIDENCE", "EXPECTED_IDENTITY_NOT_SUPPLIED")

    def test_baseline_zero(self):
        case = self.good(base=[0, 0, 0])
        self.assertStatus(self.verify(case), "FAILED", "BASELINE_ZERO_OR_NEGATIVE")

    def test_metric_mismatch(self):
        case = self.good()
        case.add("other", "measurements", "evidence/other.json", b.measurements_content([1, 2, 3], unit="s"))
        case.bundle["claims"][3]["candidateEvidenceId"] = "other"
        self.assertStatus(self.verify(case), "FAILED", "METRIC_MISMATCH")

    def test_too_few_samples(self):
        case = self.good(cand=[80, 82])
        self.assertStatus(self.verify(case), "FAILED", "TOO_FEW_SAMPLES")

    def test_time_order(self):
        case = self.good()
        case.bundle["run"]["finishedAt"] = "2026-12-29T09:00:00Z"
        self.assertStatus(self.verify(case), "FAILED", "TIME_ORDER_INVALID")


class ProjectEvidenceTests(Base):
    """Claims added for real project audits (AH-05): jobs, residue, percentiles, named checks."""

    def case(self, claims, evidence=(), tests=True):
        case = b.Case(self.root)
        if tests:
            case.add("tests", "test-results", "tests.json", b.tests_content())
        for eid, kind, content in evidence:
            case.add(eid, kind, eid + ".json", content)
        case.bundle["claims"] = [{"type": "outcome", "status": "PASS"}] + list(claims)
        return case

    def test_jobs_counts_and_omitted_failures(self):
        jobs = ("j", "job-results", b.jobs_content(["succeeded"] * 4 + ["failed"] * 2))
        ok = self.case([{"type": "jobs", "evidenceId": "j", "total": 6, "succeeded": 4, "failed": 2}], [jobs])
        result = self.verify(ok)
        self.assertIn("OUTCOME_CONTRADICTED", result["failureReasons"])  # a PASS cannot stand with failed jobs
        shutil.rmtree(self.root, ignore_errors=True)
        omitted = self.case([{"type": "jobs", "evidenceId": "j", "total": 6, "succeeded": 6, "failed": 0}], [jobs])
        self.assertStatus(self.verify(omitted), "FAILED", "JOB_COUNT_MISMATCH")
        shutil.rmtree(self.root, ignore_errors=True)
        clean = self.case([{"type": "jobs", "evidenceId": "j", "total": 3, "succeeded": 3, "failed": 0}], [("j", "job-results", b.jobs_content(["succeeded"] * 3))])
        self.assertStatus(self.verify(clean), "VERIFIED")

    def test_residue(self):
        dirty = ("r", "residue", b.residue_content([{"name": "loops", "count": 0}, {"name": "mounts", "count": 2}, {"name": "null-netns", "count": 1, "structural": True}]))
        claim_clean = self.case([{"type": "residue", "evidenceId": "r", "clean": True}], [dirty])
        result = self.verify(claim_clean)
        self.assertTrue({"RESIDUE_MISMATCH", "OUTCOME_CONTRADICTED"} <= set(result["failureReasons"]))
        shutil.rmtree(self.root, ignore_errors=True)
        honest = self.case([{"type": "residue", "evidenceId": "r", "clean": False}], [dirty])
        self.assertNotIn("RESIDUE_MISMATCH", self.verify(honest)["failureReasons"])
        shutil.rmtree(self.root, ignore_errors=True)
        structural_only = ("r", "residue", b.residue_content([{"name": "loops", "count": 0}, {"name": "null-netns", "count": 1, "structural": True}]))
        self.assertStatus(self.verify(self.case([{"type": "residue", "evidenceId": "r", "clean": True}], [structural_only])), "VERIFIED")
        shutil.rmtree(self.root, ignore_errors=True)
        self.assertStatus(self.verify(self.case([{"type": "residue", "evidenceId": "r", "clean": False}], [structural_only])), "FAILED", "RESIDUE_MISMATCH")

    def test_empty_residue_scan_is_invalid_evidence(self):
        result = self.verify(self.case([{"type": "residue", "evidenceId": "r", "clean": True}], [("r", "residue", b.residue_content([]))]))
        self.assertStatus(result, "FAILED", "EVIDENCE_CONTENT_INVALID")

    def test_percentiles_need_enough_samples(self):
        def samples(n):
            return ("m", "measurements", b.measurements_content(list(range(1, n + 1))))
        few = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 95, "value": 3}], [samples(3)])
        self.assertStatus(self.verify(few), "FAILED", "PERCENTILE_SAMPLE_TOO_SMALL")
        shutil.rmtree(self.root, ignore_errors=True)
        enough = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 95, "value": 19}], [samples(20)])
        self.assertStatus(self.verify(enough), "VERIFIED")  # nearest rank: ceil(0.95 * 20) = 19th value
        shutil.rmtree(self.root, ignore_errors=True)
        wrong = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 95, "value": 20}], [samples(20)])
        self.assertStatus(self.verify(wrong), "FAILED", "STAT_MISMATCH")
        shutil.rmtree(self.root, ignore_errors=True)
        p99 = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 99, "value": 99}], [samples(99)])
        self.assertStatus(self.verify(p99), "FAILED", "PERCENTILE_SAMPLE_TOO_SMALL")
        shutil.rmtree(self.root, ignore_errors=True)
        p99_ok = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 99, "value": 99}], [samples(100)])
        self.assertStatus(self.verify(p99_ok), "VERIFIED")
        shutil.rmtree(self.root, ignore_errors=True)
        median = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 50, "value": 2}], [samples(3)])
        self.assertStatus(self.verify(median), "VERIFIED")
        shutil.rmtree(self.root, ignore_errors=True)
        strict = {"schemaVersion": "ah.policy.v1", "minPercentileTailSamples": 5}
        tail = self.case([{"type": "percentile", "evidenceId": "m", "percentile": 95, "value": 19}], [samples(20)])
        self.assertStatus(self.verify(tail, strict), "FAILED", "PERCENTILE_SAMPLE_TOO_SMALL")

    def test_percentile_claim_shape(self):
        for bad in (0, 100, -5, 101):
            with self.subTest(bad):
                shutil.rmtree(self.root, ignore_errors=True)
                self.invalid(self.case([{"type": "percentile", "evidenceId": "m", "percentile": bad, "value": 1}]))

    def test_named_checks(self):
        no_evidence = self.case([{"type": "check", "name": "lint", "status": "PASS"}])
        self.assertStatus(self.verify(no_evidence), "INSUFFICIENT_EVIDENCE", "CHECK_PASS_WITHOUT_EVIDENCE")
        shutil.rmtree(self.root, ignore_errors=True)
        contradicted = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "t2"}], [("t2", "test-results", b.tests_content(passed=3, failed=2))])
        self.assertIn("CHECK_CONTRADICTED", self.verify(contradicted)["failureReasons"])
        shutil.rmtree(self.root, ignore_errors=True)
        empty = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "t2"}], [("t2", "test-results", b.tests_content(passed=0, failed=0, skipped=4))])
        self.assertIn("CHECK_CONTRADICTED", self.verify(empty)["failureReasons"])
        shutil.rmtree(self.root, ignore_errors=True)
        backed = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "tests"}])
        self.assertStatus(self.verify(backed), "VERIFIED")
        shutil.rmtree(self.root, ignore_errors=True)
        not_run = self.case([{"type": "check", "name": "lint", "status": "NOT_RUN"}])
        self.assertStatus(self.verify(not_run), "VERIFIED")  # honest NOT_RUN is not a failure unless the policy requires the check

    def test_required_checks(self):
        policy = {"schemaVersion": "ah.policy.v1", "requiredChecks": ["lint", "unit"]}
        missing = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "tests"}])
        self.assertStatus(self.verify(missing, policy), "INSUFFICIENT_EVIDENCE", "REQUIRED_CHECK_NOT_RUN")
        shutil.rmtree(self.root, ignore_errors=True)
        not_run = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "tests"}, {"type": "check", "name": "lint", "status": "NOT_RUN"}])
        self.assertStatus(self.verify(not_run, policy), "INSUFFICIENT_EVIDENCE", "REQUIRED_CHECK_NOT_RUN")
        shutil.rmtree(self.root, ignore_errors=True)
        failed = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "tests"}, {"type": "check", "name": "lint", "status": "FAIL"}])
        self.assertStatus(self.verify(failed, policy), "FAILED", "REQUIRED_CHECK_FAILED")
        shutil.rmtree(self.root, ignore_errors=True)
        both = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "tests"}, {"type": "check", "name": "lint", "status": "PASS", "evidenceId": "tests"}])
        self.assertStatus(self.verify(both, policy), "VERIFIED")
        shutil.rmtree(self.root, ignore_errors=True)
        unbacked = self.case([{"type": "check", "name": "unit", "status": "PASS", "evidenceId": "tests"}, {"type": "check", "name": "lint", "status": "PASS"}])
        self.assertIn("CHECK_PASS_WITHOUT_EVIDENCE", self.verify(unbacked, policy)["failureReasons"])

    def test_new_policy_fields_validated(self):
        for policy in ({"schemaVersion": "ah.policy.v1", "requiredChecks": "lint"}, {"schemaVersion": "ah.policy.v1", "requiredChecks": ["bad name"]},
                       {"schemaVersion": "ah.policy.v1", "minPercentileTailSamples": 0}):
            with self.subTest(policy):
                with self.assertRaises(InputError):
                    evidence.load_policy(policy)


class MalformedInputTests(Base):
    def test_bad_evidence_content(self):
        for label, raw in [("not json", b"{nope"), ("nan", b'{"a": NaN}'), ("infinity", b'{"a": Infinity}'), ("dup key", b'{"a":1,"a":2}'),
                           ("negative count", b.dumps(b.tests_content(passed=-1))), ("string count", b.dumps(dict(b.tests_content(), passed="10"))),
                           ("float count", b'{"schemaVersion":"ah.test-results.v1","runId":"run-0002","commitSha":"%s","passed":1.5,"failed":0,"skipped":0}' % b.COMMIT.encode()),
                           ("bool count", b.dumps(dict(b.tests_content(), passed=True))),
                           ("total mismatch", b.dumps(dict(b.tests_content(), total=99)))]:
            with self.subTest(label):
                shutil.rmtree(self.root, ignore_errors=True)
                case = self.good()
                case.add("bad", "test-results", "evidence/bad.json", raw, raw=True)
                self.assertStatus(self.verify(case), "FAILED", "EVIDENCE_CONTENT_INVALID")

    def test_bad_measurement_samples(self):
        for label, samples in [("string", ["1", "2", "3"]), ("bool", [True, False, True]), ("null", [None, 1, 2])]:
            with self.subTest(label):
                shutil.rmtree(self.root, ignore_errors=True)
                case = self.good()
                case.add("bad", "measurements", "evidence/bad.json", b.measurements_content(samples))
                self.assertStatus(self.verify(case), "FAILED", "EVIDENCE_CONTENT_INVALID")

    def test_nan_and_huge_exponent_samples(self):
        for label, text in [("NaN", b"NaN"), ("-Infinity", b"-Infinity"), ("huge", b"1e999999")]:
            with self.subTest(label):
                shutil.rmtree(self.root, ignore_errors=True)
                case = self.good()
                raw = b.dumps(b.measurements_content([1, 2, 3])).replace(b"1,", text + b",", 1)
                case.add("bad", "measurements", "evidence/bad.json", raw, raw=True)
                self.assertStatus(self.verify(case), "FAILED", "EVIDENCE_CONTENT_INVALID")

    def test_bundle_shape_errors(self):
        mutations = {
            "wrong schemaVersion": lambda d: d.update(schemaVersion="x"),
            "unknown field": lambda d: d.update(extra=1),
            "missing runId": lambda d: d.pop("runId"),
            "bad commit": lambda d: d.update(commitSha="ABC"),
            "bad status": lambda d: d["run"].update(status="OK"),
            "exit code string": lambda d: d["run"].update(exitCode="0"),
            "exit code bool": lambda d: d["run"].update(exitCode=False),
            "time without offset": lambda d: d["run"].update(startedAt="2026-12-29T10:00:00"),
            "claim unknown type": lambda d: d["claims"].append({"type": "magic"}),
            "claim typo field": lambda d: d["claims"][1].update(evidenceld="x"),
            "negative claim count": lambda d: d["claims"][1].update(failed=-1),
            "float claim count": lambda d: d["claims"][1].update(passed=1.5),
            "string number": lambda d: d["claims"][3].update(claimedChangePercent="20"),
            "bad sha": lambda d: d["evidence"][0].update(sha256="zz"),
            "origin without baseline": lambda d: d["evidence"][2].update(origin={"runId": "x", "commitSha": b.COMMIT}),
        }
        for label, mutate in mutations.items():
            with self.subTest(label):
                shutil.rmtree(self.root, ignore_errors=True)
                case = self.good()
                mutate(case.bundle)
                self.invalid(case)

    def test_malformed_json_documents(self):
        for text in [b"", b"{", b"[1,2", b'{"a": NaN}', b'{"a": 1, "a": 2}', b"\xff\xfe"]:
            with self.subTest(text[:12]):
                with self.assertRaises(InputError):
                    jsonutil.loads(text)

    def test_policy_errors(self):
        for policy in [{"schemaVersion": "ah.policy.v1", "passRequiresEvidenceKinds": ["nope"]}, {"schemaVersion": "ah.policy.v1", "bogus": 1}, {"schemaVersion": "x"}, {"schemaVersion": "ah.policy.v1", "minSamples": 0},
                       {"schemaVersion": "ah.policy.v1", "percentTolerance": "-1"}, {"schemaVersion": "ah.policy.v1", "requiredClaims": ["x"]}]:
            with self.subTest(policy):
                with self.assertRaises(InputError):
                    evidence.load_policy(policy)


class PathSafetyTests(Base):
    def attempt(self, path):
        case = self.good()
        case.add("evil", "other", "evidence/ok.txt", b"x", raw=True)
        case.entry("evil")["path"] = path
        return self.verify(case)

    def test_rejected_paths(self):
        outside = os.path.join(self.tmp, "outside.txt")
        with open(outside, "wb") as handle:
            handle.write(b"secret")
        for label, path in [("parent", "../outside.txt"), ("nested parent", "evidence/../../outside.txt"), ("absolute posix", "/etc/passwd"),
                            ("absolute windows", "C:\\Windows\\win.ini"), ("drive relative", "C:win.ini"), ("unc", "\\\\server\\share\\x"),
                            ("backslash parent", "..\\outside.txt"), ("dot segment", "./evidence/ok.txt"), ("empty segment", "evidence//ok.txt"),
                            ("reserved name", "evidence/NUL.txt"), ("trailing dot", "evidence/ok.txt."), ("stream", "evidence/ok.txt:stream"),
                            ("control char", "evidence/ok\x01.txt"), ("empty", "")]:
            with self.subTest(label):
                result = self.attempt(path)
                self.assertStatus(result, "FAILED", "PATH_NOT_ALLOWED")

    def test_symlink_rejected(self):
        case = self.good()
        target = os.path.join(self.tmp, "outside.json")
        shutil.copy(os.path.join(self.root, "evidence", "tests.json"), target)
        link = os.path.join(self.root, "evidence", "link.json")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create symlink here: %s" % exc)
        case.bundle["evidence"].append({"id": "lnk", "kind": "other", "path": "evidence/link.json", "sha256": b.sha256(read_bytes(target))})
        self.assertStatus(self.verify(case), "FAILED", "PATH_NOT_ALLOWED")

    def test_symlinked_directory_rejected(self):
        case = self.good()
        real = os.path.join(self.tmp, "realdir")
        os.makedirs(real)
        with open(os.path.join(real, "f.txt"), "wb") as handle:
            handle.write(b"x")
        try:
            os.symlink(real, os.path.join(self.root, "linkdir"), target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create symlink here: %s" % exc)
        case.bundle["evidence"].append({"id": "d", "kind": "other", "path": "linkdir/f.txt", "sha256": b.sha256(b"x")})
        self.assertStatus(self.verify(case), "FAILED", "PATH_NOT_ALLOWED")

    @unittest.skipUnless(os.name == "nt", "Windows junction (reparse point) test")
    def test_windows_junction_rejected(self):
        case = self.good()
        real = os.path.join(self.tmp, "realdir")
        os.makedirs(real)
        with open(os.path.join(real, "f.txt"), "wb") as handle:
            handle.write(b"x")
        junction = os.path.join(self.root, "junc")
        done = subprocess.run(["cmd", "/c", "mklink", "/J", junction, real], capture_output=True)
        if done.returncode != 0:
            self.skipTest("cannot create junction: %r" % done.stdout)
        case.bundle["evidence"].append({"id": "j", "kind": "other", "path": "junc/f.txt", "sha256": b.sha256(b"x")})
        self.assertStatus(self.verify(case), "FAILED", "PATH_NOT_ALLOWED")

    def test_directory_as_evidence(self):
        result = self.attempt("evidence")
        self.assertStatus(result, "FAILED", "EVIDENCE_NOT_REGULAR_FILE")

    def test_oversize_evidence(self):
        case = self.good()
        policy = {"schemaVersion": "ah.policy.v1", "maxEvidenceBytes": 10}
        self.assertStatus(self.verify(case, policy), "FAILED", "EVIDENCE_TOO_LARGE")

    def test_verifier_does_not_modify_evidence(self):
        case = self.good()
        before = {p: (os.stat(p).st_mtime_ns, b.sha256(read_bytes(p))) for p in
                  [os.path.join(self.root, "evidence", n) for n in os.listdir(os.path.join(self.root, "evidence"))]}
        self.verify(case)
        for path, snapshot in before.items():
            self.assertEqual(snapshot, (os.stat(path).st_mtime_ns, b.sha256(read_bytes(path))))


if __name__ == "__main__":
    unittest.main()
