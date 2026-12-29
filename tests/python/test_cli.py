import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import builders as b
from agent_harness import evidence, jsonutil, telemetry

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EXAMPLES = os.path.join(REPO, "examples", "ah02")
AH = os.path.join(os.path.abspath(b.TOOLS), "ah.py")


def run(*args, cwd=None):
    done = subprocess.run([sys.executable, "-I", AH, *args], capture_output=True, text=True, encoding="utf-8", cwd=cwd)
    return done.returncode, done.stdout, done.stderr


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


class CliExitCodeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ah02cli-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def bundle(self, name):
        return os.path.join(EXAMPLES, name, "bundle.json")

    def test_exit_codes(self):
        self.assertEqual(run("evidence", "verify", self.bundle("verified"))[0], 0)
        self.assertEqual(run("evidence", "verify", self.bundle("false-success"))[0], 1)
        self.assertEqual(run("evidence", "verify", self.bundle("inflated-improvement"))[0], 1)
        self.assertEqual(run("evidence", "verify", self.bundle("tampered-evidence"))[0], 1)
        self.assertEqual(run("evidence", "verify", os.path.join(self.tmp, "missing.json"))[0], 2)
        # strict policy requires out-of-band identity: absent -> insufficient evidence
        policy = os.path.join(EXAMPLES, "policy-strict.json")
        self.assertEqual(run("evidence", "verify", self.bundle("verified"), "--policy", policy)[0], 3)
        code = run("evidence", "verify", self.bundle("verified"), "--policy", policy, "--expect-run-id", b.RUN, "--expect-commit", b.COMMIT)[0]
        self.assertEqual(code, 0)
        interrupted = b.good_case(os.path.join(self.tmp, "i"), outcome="FAIL")
        interrupted.bundle["run"].update(status="INTERRUPTED", exitCode=None)
        self.assertEqual(run("evidence", "verify", interrupted.save())[0], 4)

    def test_malformed_bundle_exit_2_and_json(self):
        path = os.path.join(self.tmp, "bad.json")
        with open(path, "wb") as handle:
            handle.write(b'{"schemaVersion": NaN}')
        code, out, _ = run("evidence", "verify", path, "--report", "json")
        self.assertEqual(code, 2)
        self.assertEqual(json.loads(out)["status"], "INPUT_INVALID")

    def test_json_report_matches_library(self):
        code, out, _ = run("evidence", "verify", self.bundle("false-success"), "--report", "json")
        result = json.loads(out)
        self.assertEqual((code, result["status"], result["exitCode"]), (1, "FAILED", 1))
        self.assertIn("OUTCOME_CONTRADICTED", result["failureReasons"])

    def test_output_inside_evidence_root_refused(self):
        root = os.path.join(self.tmp, "c")
        case = b.good_case(root)
        path = case.save()
        code, out, _ = run("evidence", "verify", path, "--output", os.path.join(root, "result.json"))
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(os.path.join(root, "result.json")))
        outside = os.path.join(self.tmp, "result.json")
        code, out, _ = run("evidence", "verify", path, "--output", outside, "--report", "json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(read(outside)), json.loads(out))

    def test_telemetry_normalize_and_summarize(self):
        t = os.path.join(EXAMPLES, "telemetry")
        table = os.path.join(t, "price-table.synthetic.json")
        out1, out2 = os.path.join(self.tmp, "a.json"), os.path.join(self.tmp, "b.json")
        self.assertEqual(run("telemetry", "normalize", "--input", os.path.join(t, "claude-result.json"), "--price-table", table,
                             "--execution-mode", "subscription-cli", "--output", out1)[0], 0)
        self.assertEqual(run("telemetry", "normalize", "--input", os.path.join(t, "codex-turn.jsonl"), "--execution-mode", "subscription-cli", "--output", out2)[0], 0)
        code, out, _ = run("telemetry", "summarize", out1, out2, "--report", "json")
        summary = json.loads(out)
        self.assertEqual((code, summary["records"], len(summary["groups"])), (0, 2, 2))
        code, out, _ = run("telemetry", "summarize", out1, out1)
        self.assertEqual(code, 2)

    def test_telemetry_strict_and_input_errors(self):
        t = os.path.join(EXAMPLES, "telemetry")
        self.assertEqual(run("telemetry", "normalize", "--input", os.path.join(t, "codex-incomplete.jsonl"))[0], 0)
        self.assertEqual(run("telemetry", "normalize", "--input", os.path.join(t, "codex-incomplete.jsonl"), "--strict")[0], 3)
        self.assertEqual(run("telemetry", "normalize", "--input", os.path.join(self.tmp, "nope"))[0], 2)
        bad = os.path.join(self.tmp, "bad.jsonl")
        with open(bad, "wb") as handle:
            handle.write(b'{"type":"result","total_cost_usd":Infinity}\n')
        code, _, err = run("telemetry", "normalize", "--input", bad)
        self.assertEqual(code, 2)
        self.assertIn("input error", err)
        self.assertEqual(run("telemetry", "normalize", "--input", os.path.join(t, "claude-result.json"), "--price-table", bad)[0], 2)

    def test_launcher_works_from_other_cwd_in_isolated_mode(self):
        code, out, _ = run("--version", cwd=self.tmp)
        self.assertEqual(code, 0)
        self.assertIn("agent-harness tools", out)


class InternalErrorTests(unittest.TestCase):
    def test_unexpected_exception_is_not_a_verdict_exit(self):
        from agent_harness import cli
        original = evidence.verify
        evidence.verify = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
        try:
            code = cli.main(["evidence", "verify", os.path.join(EXAMPLES, "verified", "bundle.json"), "--report", "json"])
        finally:
            evidence.verify = original
        self.assertEqual(code, 70)
        self.assertNotIn(code, (0, 1, 2, 3, 4))


class ExampleGoldenTests(unittest.TestCase):
    """Committed examples must match the generator, and results must match committed goldens.

    Goldens are what the code produced when the examples were generated; CI runs these on
    Windows and Linux, so a platform-dependent difference fails here.
    """

    def test_examples_match_generator(self):
        tmp = tempfile.mkdtemp(prefix="ah02gen-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        out = os.path.join(tmp, "ah02")
        b.write_examples(out)
        b.write_expected(out)
        for base, _, files in os.walk(out):
            for name in files:
                generated = os.path.join(base, name)
                committed = os.path.join(EXAMPLES, os.path.relpath(generated, out))
                self.assertTrue(os.path.exists(committed), committed)
                self.assertEqual(read(generated), read(committed), os.path.relpath(generated, out))

    def test_results_match_goldens(self):
        for name, result in b.expected_outputs(EXAMPLES).items():
            with self.subTest(name):
                self.assertEqual(json.loads(read(os.path.join(EXAMPLES, "expected", name))), json.loads(json.dumps(result)))

    def test_expected_statuses(self):
        statuses = {n: json.loads(read(os.path.join(EXAMPLES, "expected", "verify-%s.json" % n)))["status"]
                    for n in ("verified", "false-success", "inflated-improvement", "tampered-evidence")}
        self.assertEqual(statuses, {"verified": "VERIFIED", "false-success": "FAILED", "inflated-improvement": "FAILED", "tampered-evidence": "FAILED"})


if __name__ == "__main__":
    unittest.main()
