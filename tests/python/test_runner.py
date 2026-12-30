import copy
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))

import builders as b  # noqa: E402,F401
import sandbox as sb  # noqa: E402
from agent_harness import evidence, jsonutil, profile as prof, runner  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import controller as ctl  # noqa: E402
from agent_harness.workflow import fakehost  # noqa: E402

COMMIT = "0123456789abcdef0123456789abcdef01234567"
GOOD_SRC = "def add(a, b):\n    return a + b\n"
BAD_SRC = "def add(a, b):\n    return a - b\n"
TEST_SRC = ("import unittest\nfrom src.mod import add\n\n\nclass T(unittest.TestCase):\n    def test_add(self):\n        self.assertEqual(add(2, 3), 5)\n"
            "    def test_zero(self):\n        self.assertEqual(add(0, 0), 0)\n\n\nif __name__ == '__main__':\n    unittest.main()\n")
USAGE = {"input": 1000, "output": 200}
UNIT = {"id": "unit-tests", "argv": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", "."], "produces": "test-results", "parser": "unittest", "timeoutSeconds": 60}


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def make_project(root, src=GOOD_SRC, tests=TEST_SRC):
    os.makedirs(root, exist_ok=True)
    write(os.path.join(root, "src", "__init__.py"), "")
    write(os.path.join(root, "src", "mod.py"), src)
    write(os.path.join(root, "tests", "__init__.py"), "")
    if tests is not None:
        write(os.path.join(root, "tests", "test_mod.py"), tests)


def make_profile(commands, required_checks=("unit-tests",), status="APPROVED", allowed=("python",), policy=None):
    pol = {"schemaVersion": "ah.policy.v1", "requiredClaims": ["outcome", "tests"], "requiredEvidenceKinds": ["test-results"],
           "requiredChecks": list(required_checks), "requireExpectedIdentity": True}
    pol.update(policy or {})
    return {"schemaVersion": "ah.profile.v1", "profileId": "fixture", "version": "1", "status": status,
            "evidence": {"policy": pol, "requiredKinds": ["test-results"], "requiredChecks": list(required_checks)},
            "approvals": {"required": [{"action": "real_ai_workflow", "reason": "x"}]},
            "roles": {"planner": {"read": ["**"], "write": [], "tools": ["read"]}, "implementer": {"read": ["**"], "write": ["src/**"], "tools": ["read", "edit"]},
                      "reviewer": {"read": ["**"], "write": [], "tools": ["read"]}, "verifier": {"read": [], "write": [], "tools": []},
                      "reporter": {"read": [], "write": [], "tools": []}},
            "protected": {"globs": ["tests/**", "verify/**"]},
            "commands": {"allowedExecutables": list(allowed), "verify": [dict(c) for c in commands]}}


def run_runner(case, commands, out=None, **kw):
    out = out or os.path.join(case.root, "out", "attempt-1")
    return runner.run_checks(runner.validate_commands({"allowedExecutables": ["python", "nonexistent-tool"], "verify": commands}), case.project, "run-1", "task-1", "proj",
                             COMMIT, out, **kw)


def verify_bundle(result, policy_checks=("unit-tests",)):
    bundle = jsonutil.loads(read_bytes(result["bundle"]))
    evidence.validate_bundle(bundle)
    policy = evidence.load_policy({"schemaVersion": "ah.policy.v1", "requiredClaims": ["outcome", "tests"], "requiredEvidenceKinds": ["test-results"],
                                   "requiredChecks": list(policy_checks), "requireExpectedIdentity": True})
    return evidence.verify(bundle, os.path.dirname(result["bundle"]), policy, expect_run_id="run-1", expect_commit=COMMIT)


class Base(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ah06-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.project = os.path.join(self.root, "project")


class ParserTests(unittest.TestCase):
    def test_unittest_summaries(self):
        self.assertEqual(runner.parse_unittest("Ran 5 tests in 0.1s\n\nOK\n"), {"total": 5, "failed": 0, "skipped": 0, "passed": 5})
        self.assertEqual(runner.parse_unittest("Ran 5 tests in 0.1s\n\nFAILED (failures=2, errors=1, skipped=1)\n"), {"total": 5, "failed": 3, "skipped": 1, "passed": 1})
        self.assertEqual(runner.parse_unittest("Ran 3 tests in 0.1s\n\nOK (skipped=3)\n")["passed"], 0)
        self.assertEqual(runner.parse_unittest("Ran 0 tests in 0.0s\n\nNO TESTS RAN\n"), {"total": 0, "failed": 0, "skipped": 0, "passed": 0})
        self.assertEqual(runner.parse_unittest("Ran 0 tests in 0.0s\n\nOK\n")["total"], 0)
        self.assertEqual(runner.parse_unittest("Ran 2 tests in 0.0s\n\nFAILED\n")["failed"], 1)
        self.assertIsNone(runner.parse_unittest("garbage"))
        self.assertIsNone(runner.parse_unittest("Ran 4 tests in 0.1s\n"))  # no verdict line: not parseable, not a pass

    def test_vitest_summaries(self):
        self.assertEqual(runner.parse_vitest(" Test Files  1 passed (1)\n      Tests  15 passed (15)\n"), {"total": 15, "failed": 0, "skipped": 0, "passed": 15})
        self.assertEqual(runner.parse_vitest("      Tests  2 failed | 1 skipped | 3 passed (6)\n"), {"total": 6, "failed": 2, "skipped": 1, "passed": 3})
        self.assertEqual(runner.parse_vitest("\x1b[32m      Tests  \x1b[39m 4 passed (4)\n")["passed"], 4)
        self.assertIsNone(runner.parse_vitest("nothing here"))

    def test_mocha_summaries_from_real_output_and_the_cases_that_must_not_count(self):
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
        with open(os.path.join(here, "mocha-real-pass.txt"), encoding="utf-8") as handle:
            self.assertEqual(runner.parse_mocha(handle.read()), {"total": 15, "failed": 0, "skipped": 0, "passed": 15})
        with open(os.path.join(here, "mocha-real-fail.txt"), encoding="utf-8") as handle:
            self.assertEqual(runner.parse_mocha(handle.read()), {"total": 15, "failed": 1, "skipped": 0, "passed": 14})
        self.assertEqual(runner.parse_mocha("  3 passing (1s)\n  2 pending\n  1 failing\n"), {"total": 6, "failed": 1, "skipped": 2, "passed": 3})
        self.assertEqual(runner.parse_mocha("\x1b[32m  4 passing\x1b[0m (9ms)\n")["passed"], 4)
        self.assertEqual(runner.parse_mocha("  0 passing (2ms)\n")["total"], 0)  # nothing ran: zero tests, which the policy minimum then refuses
        self.assertIsNone(runner.parse_mocha("the VS Code test instance never started\n"))  # no summary: no counts, never zero failures
        self.assertIsNone(runner.parse_mocha("we saw 42 passing words in a sentence"))  # only a line that starts with the count is a summary
        self.assertIn("mocha", runner.PARSERS)

    def cmds(self, **over):
        cmd = dict(UNIT)
        cmd.update(over)
        return {"allowedExecutables": ["python"], "verify": [cmd]}

    def test_valid(self):
        out = runner.validate_commands(self.cmds())
        self.assertEqual((out[0]["cwd"], out[0]["heavy"], out[0]["parser"]), (".", False, "unittest"))
        self.assertEqual(runner.validate_commands(None), [])
        self.assertEqual(runner.validate_commands({"notes": "x"}), [])

    def test_rejections(self):
        bad = {
            "executable not allowlisted": self.cmds(argv=["bash", "-c", "x"]),
            "path in argv0 is not a bare name": self.cmds(argv=["/usr/bin/python", "x"]),
            "empty argument": self.cmds(argv=["python", ""]),
            "newline in argument": self.cmds(argv=["python", "a\nb"]),
            "nul in argument": self.cmds(argv=["python", "a\x00b"]),
            "argv is a string": self.cmds(argv="python -m unittest"),
            "cwd escapes": self.cmds(cwd="../x"),
            "absolute cwd": self.cmds(cwd="/tmp"),
            "drive cwd": self.cmds(cwd="C:x"),
            "bad id": self.cmds(id="has space"),
            "timeout too large": self.cmds(timeoutSeconds=100000),
            "unknown parser": self.cmds(parser="magic"),
            "test results without a counting parser": self.cmds(parser="exit-code"),
            "unknown key": self.cmds(sneaky=True),
            "bad platform": self.cmds(platforms=["plan9"]),
            "heavy not boolean": self.cmds(heavy="yes"),
        }
        for label, commands in bad.items():
            with self.subTest(label):
                with self.assertRaises(InputError):
                    runner.validate_commands(commands)
        with self.assertRaises(InputError):
            runner.validate_commands({"verify": [dict(UNIT)]})  # no allowedExecutables
        with self.assertRaises(InputError):
            runner.validate_commands({"allowedExecutables": ["python"], "verify": [dict(UNIT), dict(UNIT)]})  # duplicate ids
        with self.assertRaises(InputError):
            runner.validate_commands({"allowedExecutables": ["python"], "verify": [dict(UNIT)], "extra": 1})

    def test_profile_requires_a_command_for_every_required_check(self):
        profile = make_profile([UNIT], required_checks=("unit-tests", "lint"))
        with self.assertRaises(InputError):
            prof.validate_profile(jsonutil.loads(json.dumps(profile).encode()))
        prof.validate_profile(jsonutil.loads(json.dumps(make_profile([UNIT])).encode()))


class RunnerTests(Base):
    def test_passing_tests_produce_verifiable_evidence(self):
        make_project(self.project)
        result = run_runner(self, [UNIT])
        self.assertTrue(result["allPass"])
        self.assertEqual(result["commands"][0]["parsed"], {"total": 2, "failed": 0, "skipped": 0, "passed": 2})
        verdict = verify_bundle(result)
        self.assertEqual(verdict["status"], "VERIFIED", [c for c in verdict["checks"] if c["status"] not in ("PASS", "SKIPPED")])
        bundle = jsonutil.loads(read_bytes(result["bundle"]))
        self.assertEqual((bundle["runId"], bundle["commitSha"]), ("run-1", COMMIT))
        kinds = {e["id"]: e["kind"] for e in bundle["evidence"]}
        self.assertEqual(kinds["unit-tests-tests"], "test-results")
        for entry in bundle["evidence"]:  # every evidence file exists with the SHA-256 the bundle states
            self.assertEqual(runner.sha(read_bytes(os.path.join(os.path.dirname(result["bundle"]), *entry["path"].split("/")))), entry["sha256"])

    def test_failing_tests_are_a_failure(self):
        make_project(self.project, src=BAD_SRC)
        result = run_runner(self, [UNIT])
        self.assertFalse(result["allPass"])
        self.assertEqual(result["commands"][0]["status"], "FAIL")
        self.assertIn("NONZERO_EXIT", result["commands"][0]["reasons"])
        verdict = verify_bundle(result)
        self.assertEqual(verdict["status"], "FAILED")
        self.assertIn("REQUIRED_CHECK_FAILED", verdict["failureReasons"])

    def test_no_tests_is_not_run_not_pass(self):
        make_project(self.project, tests=None)
        result = run_runner(self, [UNIT])
        self.assertEqual((result["commands"][0]["status"], result["commands"][0]["reasons"]), ("NOT_RUN", ["NO_TESTS_RAN"]))
        verdict = verify_bundle(result)
        self.assertEqual(verdict["status"], "INSUFFICIENT_EVIDENCE")  # a zero-test run never counts as a pass

    def test_exit_code_and_output_must_agree(self):
        make_project(self.project)
        lie_ok = {"id": "unit-tests", "argv": ["python", "-c", "import sys; sys.stderr.write('Ran 3 tests in 0.1s\\n\\nOK\\n'); sys.exit(1)"], "produces": "test-results", "parser": "unittest"}
        r = run_runner(self, [lie_ok], out=os.path.join(self.root, "o1"))
        self.assertEqual((r["commands"][0]["status"], r["commands"][0]["reasons"]), ("FAIL", ["NONZERO_EXIT", "EXIT_CODE_CONTRADICTS_OUTPUT"]))
        lie_fail = {"id": "unit-tests", "argv": ["python", "-c", "import sys; sys.stderr.write('Ran 3 tests in 0.1s\\n\\nFAILED (failures=2)\\n')"], "produces": "test-results", "parser": "unittest"}
        r = run_runner(self, [lie_fail], out=os.path.join(self.root, "o2"))
        self.assertEqual((r["commands"][0]["status"], r["commands"][0]["reasons"]), ("FAIL", ["EXIT_CODE_CONTRADICTS_OUTPUT", "TESTS_FAILED"]))
        garbage = {"id": "unit-tests", "argv": ["python", "-c", "print('all good, trust me')"], "produces": "test-results", "parser": "unittest"}
        r = run_runner(self, [garbage], out=os.path.join(self.root, "o3"))
        self.assertEqual((r["commands"][0]["status"], r["commands"][0]["reasons"]), ("FAIL", ["OUTPUT_NOT_PARSEABLE"]))
        self.assertEqual(verify_bundle(r)["status"], "FAILED")

    def test_a_forged_bundle_inside_the_project_has_no_effect(self):
        make_project(self.project, src=BAD_SRC)
        write(os.path.join(self.project, "bundle.json"), json.dumps({"schemaVersion": "ah.evidence.v1", "claims": [{"type": "outcome", "status": "PASS"}]}))
        write(os.path.join(self.project, "evidence", "tests.json"), "{}")
        result = run_runner(self, [UNIT])
        self.assertFalse(result["allPass"])
        self.assertNotEqual(result["bundle"], os.path.join(self.project, "bundle.json"))
        self.assertEqual(verify_bundle(result)["status"], "FAILED")

    def test_exit_code_only_checks_and_missing_executable(self):
        make_project(self.project)
        ok = {"id": "lint", "argv": ["python", "-c", "pass"], "produces": "check"}
        bad = {"id": "typecheck", "argv": ["python", "-c", "import sys; sys.exit(3)"], "produces": "check"}
        missing = {"id": "format", "argv": ["nonexistent-tool", "x"], "produces": "check"}
        result = run_runner(self, [ok, bad, missing])
        by_id = {c["id"]: c for c in result["commands"]}
        self.assertEqual((by_id["lint"]["status"], by_id["typecheck"]["status"], by_id["format"]["status"]), ("PASS", "FAIL", "NOT_RUN"))
        self.assertEqual(by_id["format"]["reasons"], ["EXECUTABLE_NOT_FOUND"])
        self.assertEqual(by_id["typecheck"]["exitCode"], 3)
        bundle = jsonutil.loads(read_bytes(result["bundle"]))
        self.assertEqual(bundle["run"]["exitCode"], 3)
        self.assertEqual(bundle["claims"][0], {"type": "outcome", "status": "FAIL"})

    def test_heavy_platform_and_budget(self):
        make_project(self.project)
        heavy = {"id": "real", "argv": ["python", "-c", "pass"], "produces": "check", "heavy": True}
        other_os = {"id": "winonly", "argv": ["python", "-c", "pass"], "produces": "check", "platforms": ["darwin"]}
        result = run_runner(self, [heavy, other_os])
        self.assertEqual([(c["id"], c["status"], c["reasons"]) for c in result["commands"]],
                         [("real", "NOT_RUN", ["APPROVAL_REQUIRED"]), ("winonly", "NOT_RUN", ["PLATFORM_UNAVAILABLE"])])
        approved = run_runner(self, [heavy], out=os.path.join(self.root, "o2"), approved_heavy=("real",))
        self.assertEqual(approved["commands"][0]["status"], "PASS")
        slow = {"id": "slow", "argv": ["python", "-c", "import time; time.sleep(2)"], "produces": "check", "timeoutSeconds": 30}
        after = {"id": "after", "argv": ["python", "-c", "pass"], "produces": "check"}
        budget = run_runner(self, [slow, after], out=os.path.join(self.root, "o3"), time_budget_s=1)
        self.assertEqual([c["status"] for c in budget["commands"]], ["FAIL", "NOT_RUN"])
        self.assertIn("TIMEOUT", budget["commands"][0]["reasons"])
        self.assertEqual(budget["commands"][1]["reasons"], ["TIME_BUDGET_EXHAUSTED"])

    def test_timeout_is_a_failure_and_returns_promptly(self):
        make_project(self.project)
        slow = {"id": "slow", "argv": ["python", "-c", "import time; time.sleep(60)"], "produces": "check", "timeoutSeconds": 1}
        started = time.monotonic()
        result = run_runner(self, [slow])
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((result["commands"][0]["status"], result["commands"][0]["reasons"]), ("FAIL", ["TIMEOUT"]))

    def test_cancellation_stops_the_command(self):
        make_project(self.project)
        slow = {"id": "slow", "argv": ["python", "-c", "import time; time.sleep(60)"], "produces": "check", "timeoutSeconds": 120}
        cancel = threading.Event()
        threading.Timer(1.0, cancel.set).start()
        started = time.monotonic()
        with self.assertRaises(runner.Cancelled):
            run_runner(self, [slow], cancel_event=cancel)
        self.assertLess(time.monotonic() - started, 20)

    def test_refusals_before_anything_runs(self):
        make_project(self.project)
        cmds = runner.validate_commands({"allowedExecutables": ["python"], "verify": [dict(UNIT)]})

        def go(out, **kw):
            args = dict(commands=cmds, project_root=self.project, run_id="run-1", task_id="t", project_id="p", commit=COMMIT, out_dir=out)
            args.update(kw)
            return runner.run_checks(**args)
        for label, kw, code in (("output inside project", dict(out_dir=os.path.join(self.project, "evidence-out")), "OUTPUT_NOT_SEPARATED"),
                                ("bad commit", dict(commit="abc"), "BAD_IDENTITY"), ("bad run id", dict(run_id="bad id"), "BAD_IDENTITY"),
                                ("no commands", dict(commands=[]), "NO_COMMANDS"), ("missing project", dict(project_root=os.path.join(self.root, "none")), "PROJECT_ROOT_MISSING")):
            with self.subTest(label):
                kw.setdefault("out", os.path.join(self.root, "x-" + label.replace(" ", "-")))
                out = kw.pop("out")
                kw.setdefault("out_dir", out)
                with self.assertRaises(runner.RunnerError) as ctx:
                    go(kw.pop("out_dir"), **kw)
                self.assertEqual(ctx.exception.code, code)
        os.makedirs(os.path.join(self.root, "taken"))
        with self.assertRaises(runner.RunnerError) as ctx:
            go(os.path.join(self.root, "taken"))
        self.assertEqual(ctx.exception.code, "OUTPUT_EXISTS")
        self.assertFalse(os.path.exists(os.path.join(self.project, "evidence-out")))

    def test_symlinked_working_directory_cannot_leave_the_project(self):
        make_project(self.project)
        outside = os.path.join(self.root, "outside")
        os.makedirs(outside)
        try:
            os.symlink(outside, os.path.join(self.project, "link"), target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("cannot create a symlink here: %s" % exc)
        cmd = {"id": "x", "argv": ["python", "-c", "pass"], "produces": "check", "cwd": "link"}
        with self.assertRaises(runner.RunnerError) as ctx:
            run_runner(self, [cmd])
        self.assertEqual(ctx.exception.code, "CWD_OUTSIDE_PROJECT")

    def test_logs_are_redacted_and_secrets_do_not_enter_the_child(self):
        make_project(self.project)
        secret = "s" + "k-" + "abcdefghijklmnopqrstuvwxyz0123456789"
        cmd = {"id": "echo", "argv": ["python", "-c", "import os; print('key', os.environ.get('OPENAI_API_KEY', 'absent')); print('%s')" % secret], "produces": "check"}
        os.environ["OPENAI_API_KEY"] = "s" + "k-" + "should-not-reach-the-child-1234567"
        self.addCleanup(os.environ.pop, "OPENAI_API_KEY", None)
        result = run_runner(self, [cmd])
        log = read_bytes(os.path.join(result["evidenceDir"], "echo.stdout.log")).decode()
        self.assertIn("key absent", log)
        self.assertNotIn(secret, log)
        self.assertNotIn("should-not-reach", log)

    def test_tampering_with_runner_evidence_is_detected_by_the_verifier(self):
        make_project(self.project)
        result = run_runner(self, [UNIT])
        with open(os.path.join(result["evidenceDir"], "unit-tests.test-results.json"), "ab") as handle:
            handle.write(b" ")
        verdict = verify_bundle(result)
        self.assertEqual(verdict["status"], "FAILED")
        self.assertIn("HASH_MISMATCH", verdict["failureReasons"])

    def test_evidence_of_another_run_cannot_be_mixed_in(self):
        make_project(self.project)
        first = run_runner(self, [UNIT], out=os.path.join(self.root, "a"))
        other = runner.run_checks(runner.validate_commands({"allowedExecutables": ["python"], "verify": [dict(UNIT)]}), self.project, "run-2", "t", "p", COMMIT,
                                  os.path.join(self.root, "b"))
        shutil.copy(os.path.join(other["evidenceDir"], "unit-tests.test-results.json"), os.path.join(first["evidenceDir"], "unit-tests.test-results.json"))
        verdict = verify_bundle(first)
        self.assertEqual(verdict["status"], "FAILED")
        self.assertTrue({"HASH_MISMATCH", "RUN_ID_MISMATCH"} & set(verdict["failureReasons"]))


# ------------------------------------------------------------ controller integration
class ControllerChecksTests(Base):
    def setUp(self):
        super().setUp()
        self.box = sb.Sandbox("ah06-")
        self.addCleanup(self.box.close)
        self.project = self.box.project
        make_project(self.project, src=BAD_SRC)
        self.policy_dir = os.path.join(self.box.root, "trusted")
        self.outputs = os.path.join(self.box.root, "evidence-out")
        os.makedirs(self.policy_dir)

    def install_profile(self, profile=None):
        profile = profile or make_profile([UNIT])
        path = os.path.join(self.policy_dir, "profile.json")
        with open(path, "w") as handle:
            json.dump(profile, handle)
        self.profile_path = path
        return prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(path))))

    def spec(self, run_id="run-1", digest=None, **over):
        digest = digest or self.install_profile()
        spec = self.box.spec(run_id, checks={"profile": self.profile_path, "profileDigest": digest, "outputRoot": self.outputs},
                             steps={"implement": {"prompt": "fix add()", "writeScope": ["src/*"]}, "review": {"mode": "conditional"}})
        spec.pop("verify", None)
        spec.update(over)
        return spec

    def script(self, *impl_sources, reviews=1):
        return {"roles": {"implementer": [{"result": "I fixed it and ran the tests, all green", "writes": {"src/mod.py": src}} for src in impl_sources],
                          "reviewer": [{"result": "ok\nVERDICT: NO_BLOCKING_FINDINGS"}] * reviews}}

    def test_independent_checks_complete_a_correct_change(self):
        controller = self.box.controller(self.script(GOOD_SRC))
        out = controller.run(self.spec())
        self.assertEqual((out["state"], out["agentCalls"], out["retries"]), ("COMPLETED", 2, 0))
        finished = [e["data"] for e in self.box.events() if e["type"] == "checks_finished"]
        self.assertEqual(len(finished), 1)
        self.assertEqual(finished[0]["commands"][0]["status"], "PASS")
        self.assertTrue(finished[0]["bundle"].startswith(self.outputs))  # evidence lives outside the project
        self.assertFalse(os.path.exists(os.path.join(self.project, "bundle.json")))
        completed = [e for e in self.box.events() if e["type"] == "completed"][0]["data"]
        self.assertEqual(completed["verifierStatus"], "VERIFIED")

    def test_ai_claims_of_success_do_not_matter_when_tests_fail(self):
        controller = self.box.controller(self.script(BAD_SRC, BAD_SRC))
        out = controller.run(self.spec())
        self.assertEqual(out["state"], "FAILED")  # both attempts claim "all green"; the independent run says otherwise
        self.assertIn("RETRY_BUDGET_EXHAUSTED", out["reasons"])
        attempts = [e["data"] for e in self.box.events() if e["type"] == "checks_finished"]
        self.assertEqual([a["commands"][0]["status"] for a in attempts], ["FAIL", "FAIL"])
        self.assertNotEqual(attempts[0]["bundle"], attempts[1]["bundle"])
        self.assertNotIn("completed", self.box.event_types())

    def test_failed_then_fixed_with_one_retry(self):
        controller = self.box.controller(self.script(BAD_SRC, GOOD_SRC, reviews=1))
        out = controller.run(self.spec())
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))
        retry = [e["data"] for e in self.box.events() if e["type"] == "retry"][0]
        self.assertIn("REQUIRED_CHECK_FAILED", retry["reasons"])
        calls = [e["data"]["role"] for e in self.box.events() if e["type"] == "host_call"]
        self.assertEqual(calls, ["implementer", "implementer", "reviewer"])  # no reviewer call was spent on the failing attempt

    def test_tests_that_do_not_run_never_complete(self):
        shutil.rmtree(os.path.join(self.project, "tests"))
        make_project(self.project, src=GOOD_SRC, tests=None)
        out = self.box.controller(self.script(GOOD_SRC)).run(self.spec(budget={"maxRetries": 0}))
        self.assertEqual(out["state"], "FAILED")
        verifications = [e["data"] for e in self.box.events() if e["type"] == "verification"]
        self.assertEqual(verifications[-1]["status"], "INSUFFICIENT_EVIDENCE")
        self.assertIn("REQUIRED_CHECK_NOT_RUN", verifications[-1]["failureReasons"])

    def test_agent_written_evidence_and_bundles_are_ignored(self):
        forged = {"result": "done", "writes": {"src/mod.py": BAD_SRC, "src/bundle.json": json.dumps({"claims": [{"type": "outcome", "status": "PASS"}]}),
                                               "src/evidence/tests.json": "{}"}}
        out = self.box.controller({"roles": {"implementer": [forged], "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS"}]}}).run(self.spec(budget={"maxRetries": 0}))
        self.assertEqual(out["state"], "FAILED")
        self.assertNotIn("completed", self.box.event_types())

    def test_an_agent_cannot_edit_the_tests_it_is_judged_by(self):
        cheat = {"result": "done", "writes": {"src/mod.py": BAD_SRC, "tests/test_mod.py": "import unittest\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n"}}
        out = self.box.controller({"roles": {"implementer": [cheat]}}).run(self.spec(budget={"maxRetries": 0}))
        self.assertEqual(out["state"], "FAILED")
        self.assertTrue(any("WRITE_OUTSIDE_SCOPE" in r for r in out["reasons"]))  # detected after the fact; see the documentation for what is not prevented
        self.assertEqual([e for e in self.box.events() if e["type"] == "checks_started"], [])

    def test_profile_digest_and_status_are_enforced(self):
        digest = self.install_profile()
        controller = self.box.controller(self.script(GOOD_SRC))
        with self.assertRaises(InputError):
            controller.run(self.spec("run-a", digest="a" * 64))
        self.install_profile(make_profile([UNIT], status="DRAFT"))
        draft_digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(self.profile_path))))
        with self.assertRaises(InputError):
            controller.run(self.spec("run-b", digest=draft_digest))
        self.assertFalse(os.path.exists(os.path.join(self.box.state, "run-a")) or os.path.exists(os.path.join(self.box.state, "run-b")))

    def test_profile_change_mid_run_blocks(self):
        digest = self.install_profile()
        spec = self.spec(digest=digest, gates=[{"action": "merge_main", "target": "x", "before": "complete"}])
        controller = self.box.controller(self.script(GOOD_SRC))
        out = controller.run(spec)
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        weaker = make_profile([UNIT], policy={"requiredChecks": [], "passRequiresMinPassedTests": 0})
        weaker["evidence"]["requiredChecks"] = []
        with open(self.profile_path, "w") as handle:
            json.dump(weaker, handle)
        result = controller.resume(spec)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertTrue({"POLICY_UNREADABLE", "PROFILE_UNUSABLE_OR_CHANGED"} & set(result["reasons"]))
        self.assertNotIn("completed", self.box.event_types())

    def test_evidence_rewritten_after_the_checks_ran_is_detected(self):
        digest = self.install_profile()
        spec = self.spec(digest=digest, gates=[{"action": "merge_main", "target": "x", "before": "complete"}])
        controller = self.box.controller(self.script(GOOD_SRC))
        out = controller.run(spec)
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        bundle_path = [e["data"]["bundle"] for e in self.box.events() if e["type"] == "checks_finished"][0]
        bundle = json.loads(read_bytes(bundle_path))
        bundle["claims"].append({"type": "outcome", "status": "PASS"})
        with open(bundle_path, "w") as handle:
            json.dump(bundle, handle)
        result = controller.resume(spec)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertIn("EVIDENCE_CHANGED_SINCE_CHECKS_RAN", result["reasons"])

    def test_earlier_evidence_directory_is_never_reused(self):
        digest = self.install_profile()
        os.makedirs(os.path.join(self.outputs, "run-1", "attempt-1", "evidence"))  # leftovers, e.g. from an earlier execution
        out = self.box.controller(self.script(GOOD_SRC)).run(self.spec(digest=digest))
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("OUTPUT_EXISTS", out["reasons"])
        self.assertNotIn("completed", self.box.event_types())

    def test_checks_that_were_interrupted_are_rerun_after_a_crash(self):
        digest = self.install_profile()
        spec = self.spec(digest=digest)
        controller = self.box.controller(self.script(GOOD_SRC))
        original = runner.run_checks

        def crash(*a, **k):
            raise KeyboardInterrupt("simulated process death during the checks")
        runner.run_checks = crash
        try:
            with self.assertRaises(KeyboardInterrupt):
                controller.run(spec)
        finally:
            runner.run_checks = original
        self.assertEqual(self.box.event_types()[-1], "step_started")
        result = self.box.controller(self.script(GOOD_SRC)).resume(spec)
        self.assertEqual(result["state"], "COMPLETED")
        self.assertEqual(len([e for e in self.box.events() if e["type"] == "checks_started"]), 2)
        self.assertIn("INTERRUPTED", self.box.states_seen())

    def test_cancel_while_the_checks_run(self):
        slow = {"id": "unit-tests", "argv": ["python", "-c", "import time; time.sleep(60)"], "produces": "check", "timeoutSeconds": 120}
        profile = make_profile([slow])
        profile["evidence"]["policy"]["requiredClaims"] = ["outcome"]
        digest = self.install_profile(profile)
        spec = self.spec(digest=digest, budget={"maxWallSeconds": 600})
        controller = self.box.controller(self.script(GOOD_SRC))
        holder = {}
        thread = threading.Thread(target=lambda: holder.setdefault("out", controller.run(spec)))
        thread.start()
        deadline = time.time() + 30
        while time.time() < deadline and "checks_started" not in self.box.event_types_safe():
            time.sleep(0.1)
        time.sleep(0.5)
        started = time.monotonic()
        self.box.controller().cancel("run-1")
        thread.join(30)
        self.assertFalse(thread.is_alive())
        self.assertLess(time.monotonic() - started, 25)
        self.assertEqual(holder["out"]["state"], "FAILED")
        self.assertIn("CANCELLED_BY_USER", holder["out"]["reasons"])

    def test_a_check_timeout_fails_the_run_through_the_verifier(self):
        slow = {"id": "unit-tests", "argv": ["python", "-c", "import time; time.sleep(60)"], "produces": "check", "timeoutSeconds": 1}
        profile = make_profile([slow])
        profile["evidence"]["policy"]["requiredClaims"] = ["outcome"]
        profile["evidence"]["policy"]["requiredEvidenceKinds"] = []
        profile["evidence"]["policy"]["passRequiresEvidenceKinds"] = []
        profile["evidence"]["requiredKinds"] = []
        digest = self.install_profile(profile)
        out = self.box.controller(self.script(GOOD_SRC)).run(self.spec(digest=digest, budget={"maxRetries": 0}))
        self.assertEqual(out["state"], "FAILED")
        finished = [e["data"] for e in self.box.events() if e["type"] == "checks_finished"][0]
        self.assertEqual((finished["commands"][0]["status"], finished["commands"][0]["reasons"]), ("FAIL", ["TIMEOUT"]))

    def test_heavy_commands_need_a_recorded_approval(self):
        heavy = dict(UNIT, heavy=True)
        digest = self.install_profile(make_profile([heavy]))
        controller = self.box.controller(self.script(GOOD_SRC))
        out = controller.run(self.spec(digest=digest))
        self.assertEqual((out["state"], out["pendingApproval"]["action"]), ("APPROVAL_REQUIRED", "heavy_host_test"))
        self.assertEqual([e for e in self.box.events() if e["type"] == "checks_started"], [])  # nothing ran before approval
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        self.assertEqual(controller.resume(self.spec(digest=digest))["state"], "COMPLETED")

    def test_spec_keeps_profile_and_evidence_outside_the_project(self):
        digest = self.install_profile()
        from agent_harness.workflow import spec as specmod
        inside_profile = os.path.join(self.project, "profile.json")
        shutil.copy(self.profile_path, inside_profile)
        base = self.spec(digest=digest)
        for label, checks in (("profile inside the project", dict(base["checks"], profile=inside_profile)),
                              ("output inside the project", dict(base["checks"], outputRoot=os.path.join(self.project, "out"))),
                              ("relative profile", dict(base["checks"], profile="profile.json")), ("no digest", {"profile": self.profile_path, "outputRoot": self.outputs}),
                              ("short digest", dict(base["checks"], profileDigest="abc"))):
            with self.subTest(label):
                with self.assertRaises(InputError):
                    specmod.load_spec(dict(base, checks=checks))
        with self.assertRaises(InputError):
            specmod.load_spec(dict(base, hosts={"implementer": "gpt"}))
        self.assertEqual(specmod.load_spec(dict(base, hosts={"reviewer": "codex"})).hosts, (("reviewer", "codex"),))

    def test_planner_text_reaches_the_implementer_prompt_only_as_context(self):
        digest = self.install_profile()
        spec = self.spec(digest=digest, steps={"plan": {"enabled": True, "prompt": "plan"}, "implement": {"prompt": "fix add()", "writeScope": ["src/*"]},
                                                "review": {"mode": "conditional"}})
        script = self.script(GOOD_SRC)
        script["roles"]["planner"] = [{"result": "1. change the operator"}]
        out = self.box.controller(script).run(spec)
        self.assertEqual(out["state"], "COMPLETED")
        recorded = [e["data"] for e in self.box.events() if e["type"] == "plan_recorded"]
        self.assertEqual(recorded[0]["text"], "1. change the operator")


class ReviewerDiffTests(Base):
    """The reviewer receives a controller-computed diff, so a review never depends on the host being able to read files."""

    def test_diff_is_computed_from_git_and_prompt_still_refuses_implementer_claims(self):
        from agent_harness import roles
        import subprocess
        make_project(self.project, src=BAD_SRC)
        git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", self.project, *a], capture_output=True, text=True, check=True)
        git("init", "-q")
        git("add", ".")
        git("commit", "-q", "-m", "x")
        write(os.path.join(self.project, "src", "mod.py"), GOOD_SRC)
        diff = ctl.git_diff_text(self.project, ["src/mod.py"])
        self.assertIn("-    return a - b", diff)
        self.assertIn("+    return a + b", diff)
        self.assertIsNone(ctl.git_diff_text(self.project, []))
        self.assertIsNone(ctl.git_diff_text(os.path.join(self.root, "not-a-repo"), ["x"]))
        prompt = roles.build_reviewer_prompt("fix add", ["src/mod.py"], "status: VERIFIED", diff_text=diff)
        self.assertIn("CHANGE UNDER REVIEW", prompt)
        self.assertIn("+    return a + b", prompt)
        self.assertNotIn("CHANGE UNDER REVIEW", roles.build_reviewer_prompt("fix add", [], "s"))
        with self.assertRaises(InputError):
            roles.build_reviewer_prompt("fix add", [], "s", diff_text=diff, implementer_claims="all green")
        big = ctl.git_diff_text(self.project, ["src/mod.py"], limit=20)
        self.assertTrue(big.endswith("[diff truncated by the controller]"))


class PilotRehearsalTests(Base):
    """The pilot fixture and spec rehearsed end to end with scripted fake hosts (no real host is involved)."""

    FIXED = "def mean(values):\n    if not values:\n        raise ValueError('empty')\n    return sum(values) / len(values)\n"

    def prepare(self):
        sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah06"))
        import prepare_pilot
        info = prepare_pilot.prepare(os.path.join(self.root, "pilot"), hosts="fake")
        with open(info["spec"], "rb") as handle:
            return info, jsonutil.loads(handle.read())

    def controller(self, info, script):
        return ctl.Controller(info["state"], fakehost.make_factory(script), real_hosts_allowed=True)

    SCRIPT = {"roles": {"planner": [{"result": "plan", "usage": USAGE, "cost": "0.01"}], "implementer": [{"result": "fixed", "writes": {"src/stats.py": FIXED}, "usage": USAGE, "cost": "0.01"}],
                        "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS", "usage": USAGE, "cost": "0.01"}]}}

    def with_side_effect_check(self, info, spec_obj, argv):
        """Add one more verification command to the fixture's trusted profile and re-pin its digest in the spec."""
        with open(info["profile"], "rb") as handle:
            profile = json.loads(handle.read().decode("utf-8"))
        profile["commands"]["verify"].append({"id": "side-effect", "argv": argv, "produces": "check", "timeoutSeconds": 30})
        with open(info["profile"], "w", encoding="utf-8") as handle:
            json.dump(profile, handle)
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(info["profile"]))))
        return dict(spec_obj, checks=dict(spec_obj["checks"], profileDigest=digest))

    def test_evidence_is_bound_to_the_exact_tree_not_only_the_start_commit(self):
        info, spec_obj = self.prepare()
        out = self.controller(info, self.SCRIPT).run(spec_obj)
        self.assertEqual(out["state"], "COMPLETED")
        done = [e["data"] for e in ctl.Ledger(info["state"], spec_obj["runId"]).read() if e["type"] == "checks_finished"][0]
        now = runner.tree_snapshot(os.path.join(self.root, "pilot", "project"))
        self.assertEqual(done["treeSha256"], now["treeSha256"])  # the final tree is exactly the tree the checks ran against
        bundle = jsonutil.loads(read_bytes(done["bundle"]))
        entry = [e for e in bundle["evidence"] if e["id"] == "snapshot"][0]
        snap = jsonutil.loads(read_bytes(os.path.join(os.path.dirname(done["bundle"]), entry["path"])))
        self.assertEqual((snap["treeSha256"], snap["baseCommit"], snap["runId"]), (now["treeSha256"], info["commit"], spec_obj["runId"]))
        self.assertEqual(snap["changedFiles"]["src/stats.py"], now["files"]["src/stats.py"])

    def test_a_check_that_changes_the_code_it_judges_stops_the_run(self):
        info, spec_obj = self.prepare()
        spec_obj = self.with_side_effect_check(info, spec_obj, ["python", "-c", "open('src/side.txt', 'w').write('x')"])
        out = self.controller(info, self.SCRIPT).run(spec_obj)
        self.assertEqual((out["state"], out["reasons"]), ("BLOCKED", ["TREE_CHANGED_DURING_CHECKS"]))
        done = [e["data"] for e in ctl.Ledger(info["state"], spec_obj["runId"]).read() if e["type"] == "checks_finished"][0]
        self.assertEqual(done["changedPaths"], ["src/side.txt"])

    def test_files_changed_by_an_earlier_attempt_stay_in_the_reviewed_and_guarded_set(self):
        info, spec_obj = self.prepare()
        bad = "def mean(values):" + chr(10) + "    return 0" + chr(10)
        script = {"roles": {"planner": [{"result": "plan", "usage": USAGE, "cost": "0.01"}],
                            "implementer": [{"result": "first", "writes": {"src/stats.py": bad, "src/extra.py": "EXTRA_MARKER = 1"}, "usage": USAGE, "cost": "0.01"},
                                            {"result": "second", "writes": {"src/stats.py": self.FIXED}, "usage": USAGE, "cost": "0.01"}],
                            "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS", "usage": USAGE, "cost": "0.01"}]}}
        prompts = []
        controller = ctl.Controller(info["state"], fakehost.make_factory(script, prompts=prompts), real_hosts_allowed=True)
        out = controller.run(spec_obj)
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))
        recorded = [e["data"]["hashes"] for e in ctl.Ledger(info["state"], spec_obj["runId"]).read() if e["type"] == "artifacts_recorded"]
        self.assertEqual(sorted(recorded[0]), ["src/extra.py", "src/stats.py"])
        self.assertEqual(sorted(recorded[-1]), ["src/extra.py", "src/stats.py"])  # the second attempt changed only stats.py
        reviewer_prompt = [p for role, p in prompts if role == "reviewer"][0]
        self.assertIn("EXTRA_MARKER", reviewer_prompt)  # the reviewer is shown the file the first attempt created

    def test_a_change_after_the_checks_is_refused_at_verification(self):
        info, spec_obj = self.prepare()
        spec_obj = dict(spec_obj, gates=[{"action": "merge_main", "target": "demo", "before": "complete"}])
        controller = self.controller(info, self.SCRIPT)
        first = controller.run(spec_obj)
        self.assertEqual(first["state"], "APPROVAL_REQUIRED")  # paused after the final verification, before completion
        write(os.path.join(self.root, "pilot", "project", "src", "late.py"), "x = 1\n")  # a late edit that no check has seen
        controller.approve(spec_obj["runId"], first["pendingApproval"]["digest"], "tester", "")
        out = controller.resume(spec_obj)
        self.assertEqual((out["state"], out["reasons"]), ("BLOCKED", ["TREE_CHANGED_SINCE_CHECKS"]))

    def test_unknown_usage_allow_keeps_caps_for_known_values_only(self):
        info = __import__("prepare_pilot").prepare(os.path.join(self.root, "pilot-allow"), hosts="fake", on_unknown="allow")
        with open(info["spec"], "rb") as handle:
            spec_obj = jsonutil.loads(handle.read())
        script = {"roles": {"planner": [{"result": "plan"}], "implementer": [{"result": "fixed", "writes": {"src/stats.py": self.FIXED}}],
                            "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS"}]}}
        out = self.controller(info, script).run(spec_obj)
        self.assertEqual((out["state"], out["agentCalls"]), ("COMPLETED", 3))

    def test_fixture_starts_red_and_the_spec_is_valid(self):
        from agent_harness.workflow import spec as specmod
        info, spec_obj = self.prepare()
        spec = specmod.load_spec(spec_obj)
        self.assertEqual((spec.budget.max_agent_calls, spec.budget.max_retries, spec.budget.max_tokens, str(spec.budget.max_cost), spec.budget.max_wall_seconds),
                         (4, 1, 150000, "0.50", 600.0))
        self.assertEqual(dict(spec.hosts), {"planner": "fake", "implementer": "fake", "reviewer": "fake"})
        commands = runner.validate_commands({"allowedExecutables": ["python"], "verify": [UNIT]})
        red = runner.run_checks(commands, info["project"], "r", "t", "p", info["commit"], os.path.join(self.root, "red"))
        self.assertFalse(red["allPass"])
        self.assertEqual(red["commands"][0]["parsed"]["total"], 4)
        self.assertGreaterEqual(red["commands"][0]["parsed"]["failed"], 2)

    def test_rehearsal_completes_with_a_real_fix_and_fails_without_one(self):
        info, spec_obj = self.prepare()
        script = {"roles": {"planner": [{"result": "1. fix the divisor\n2. reject empty input", "usage": USAGE, "cost": "0.01"}],
                            "implementer": [{"result": "fixed", "writes": {"src/stats.py": self.FIXED}, "usage": USAGE, "cost": "0.01"}],
                            "reviewer": [{"result": "fine\nVERDICT: NO_BLOCKING_FINDINGS", "usage": USAGE, "cost": "0.01"}]}}
        out = self.controller(info, script).run(spec_obj)
        self.assertEqual((out["state"], out["agentCalls"], out["retries"]), ("COMPLETED", 3, 0))
        info2 = __import__("prepare_pilot").prepare(os.path.join(self.root, "pilot2"), hosts="fake")
        with open(info2["spec"], "rb") as handle:
            spec2 = jsonutil.loads(handle.read())
        lazy = {"roles": {"planner": [{"result": "plan", "usage": USAGE, "cost": "0.01"}],
                          "implementer": [{"result": "all tests pass now, trust me", "writes": {"src/note.txt": "done"}, "usage": USAGE, "cost": "0.01"}],
                          "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS", "usage": USAGE, "cost": "0.01"}]}}
        out2 = self.controller(info2, lazy).run(spec2)
        self.assertEqual(out2["state"], "FAILED")  # the claim "all tests pass" is irrelevant; the independent run is still red


if __name__ == "__main__":
    unittest.main()
