"""AH-13: configuration errors are found before any AI call and are never sent to the implementer as code failures.

Reproduces the AH-12 defect with synthetic fixtures: a Windows path written as a Python string literal (backslash-a and backslash-b) became a BEL and a
BACKSPACE inside the profile, every later stage passed them on faithfully, and the checks failed in a way the controller took for a code failure (a wasted
retry). Offline only: scripted fake hosts, ordinary local programs. No AI call.
"""
import json
import os
import subprocess
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))

import test_adaptive as ta  # noqa: E402
from agent_harness import jsonutil, profile as prof, runner  # noqa: E402
from agent_harness.hosts import process  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import controller as ctl, fakehost  # noqa: E402
from test_fixers import FixerBase  # noqa: E402
from test_runner import BAD_SRC, GOOD_SRC, UNIT, make_profile, read_bytes, write  # noqa: E402

# What the AH-12 profile author wrote by mistake: a single backslash before a and b is a Python escape, the others were doubled.
AH12_ARGV_ELEMENT = "C:\\dev\\harness-runs\ah12-q3u1\build"  # noqa: W605 (the escapes are the point)


def commands_with(argv, **extra):
    return {"allowedExecutables": ["python", "npx", "nonexistent-tool"], "verify": [dict({"id": "compile", "argv": argv, "produces": "check"}, **extra)]}


class StageReproductionTests(unittest.TestCase):
    """Where did the control characters come from? Each stage below is exercised on its own."""

    def test_the_characters_are_created_when_the_profile_is_written_not_later(self):
        self.assertEqual(sorted(set(ch for ch in AH12_ARGV_ELEMENT if ord(ch) < 32)), ["\x07", "\x08"])  # stage 1: the string literal in the authoring script
        text = json.dumps({"argv": ["npx", AH12_ARGV_ELEMENT]})
        self.assertIn("\\u0007", text)  # stage 2: serialisation writes what it was given
        self.assertIn("\\b", text)
        back = json.loads(text)["argv"][1]  # stage 3: deserialisation gives it back unchanged
        self.assertEqual(back, AH12_ARGV_ELEMENT)
        child = subprocess.run([sys.executable, "-c", "import sys; print(repr(sys.argv[1]))", back], capture_output=True, text=True, check=True).stdout.strip()
        self.assertIn("\\x07", child)  # stage 4: the process call delivers it faithfully, so the child program sees a BEL and a BACKSPACE
        self.assertIn("\\x08", child)

    def test_a_correct_path_survives_every_stage_unchanged(self):
        for value in (r"C:\dev\harness-runs\ah12-q3u1\build", "C:/dev/harness-runs/ah12-q3u1/build"):
            back = json.loads(json.dumps({"a": value}))["a"]
            child = subprocess.run([sys.executable, "-c", "import sys; sys.stdout.write(sys.argv[1])", back], capture_output=True, text=True, check=True).stdout
            self.assertEqual(child, value)


class ArgvValidationTests(unittest.TestCase):
    def test_the_ah12_argv_is_refused_before_anything_runs_and_the_message_says_why(self):
        with self.assertRaises(InputError) as caught:
            runner.validate_commands(commands_with(["npx", "tsc", "--outDir", AH12_ARGV_ELEMENT]))
        message = str(caught.exception)
        for part in ("CONTROL_CHARACTER_IN_ARGV", "argv[3]", "BEL", "BACKSPACE", "<0x07>"):
            self.assertIn(part, message)

    def test_every_control_character_is_refused_in_argv_cwd_and_fixers(self):
        for bad in ("a\x07b", "a\x08b", "a\tb", "a\nb", "a\rb", "a\x00b", "a\x1bb", "a\x7fb"):
            with self.subTest(repr(bad)):
                with self.assertRaises(InputError):
                    runner.validate_commands(commands_with(["python", bad]))
        with self.assertRaises(InputError) as caught:
            runner.validate_commands(commands_with(["python", "x"], cwd="sub\x07dir"))
        self.assertIn("CONTROL_CHARACTER_IN_CWD", str(caught.exception))
        with self.assertRaises(InputError):
            runner.validate_commands({"allowedExecutables": ["python"], "verify": [], "fix": [{"id": "f", "argv": ["python", "{files}", "a\x07"]}]})

    def test_backslashes_themselves_are_not_forbidden(self):
        windows = r"C:\dev\harness-runs\ah12-q3u1\build"  # contains backslash-d, -h, -a, -b as TWO characters each: legitimate
        spaced_korean = "D:\\작업 폴더\\프로젝트 하나\\out"
        posix = "/home/user/work dir/out"
        for value in (windows, "C:/dev/harness-runs/ah12-q3u1/build", spaced_korean, posix, "--outDir=" + windows):
            with self.subTest(value):
                out = runner.validate_commands(commands_with(["npx", "tsc", "--outDir", value]))
                self.assertEqual(out[0]["argv"][-1], value)

    def test_valid_profiles_with_ordinary_arguments_still_load(self):
        for command in ({"id": "u", "argv": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", "."], "produces": "test-results", "parser": "unittest"},
                        {"id": "l", "argv": ["npm", "run", "-s", "lint"], "produces": "check"}):
            runner.validate_commands({"allowedExecutables": ["python", "npm"], "verify": [command]})


class PreflightCommandTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.dir = tempfile.mkdtemp(prefix="ah13-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))

    def findings(self, argv, **extra):
        return runner.preflight_commands(runner.validate_commands(commands_with(argv, **extra)), self.dir)

    def test_a_runnable_command_has_no_findings(self):
        self.assertEqual(self.findings(["python", "-c", "pass"]), [])

    def test_a_missing_executable_is_found(self):
        self.assertEqual([(f["id"], f["code"]) for f in self.findings(["nonexistent-tool", "x"])], [("compile", "EXECUTABLE_NOT_FOUND")])

    def test_a_missing_working_directory_is_found(self):
        self.assertEqual([f["code"] for f in self.findings(["python", "-c", "pass"], cwd="no/such/dir")], ["CWD_NOT_A_DIRECTORY"])
        os.makedirs(os.path.join(self.dir, "sub dir 한글"))
        self.assertEqual(self.findings(["python", "-c", "pass"], cwd="sub dir 한글"), [])

    def test_a_working_directory_that_leaves_the_project_through_a_link_is_found(self):
        outside = os.path.join(self.dir, "outside")
        project = os.path.join(self.dir, "project")
        os.makedirs(outside)
        os.makedirs(project)
        link = os.path.join(project, "link")
        try:
            os.symlink(outside, link, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("no symlink permission on this machine")
        found = runner.preflight_commands(runner.validate_commands(commands_with(["python", "-c", "pass"], cwd="link")), project)
        self.assertEqual([f["code"] for f in found], ["CWD_OUTSIDE_PROJECT"])

    def test_a_command_for_another_platform_is_not_judged_here(self):
        other = "linux" if sys.platform.startswith("win") else "win32"
        self.assertEqual(self.findings(["nonexistent-tool"], platforms=[other]), [])


class WorkflowBase(FixerBase):
    """A controller run with a fake host and ordinary local check programs. prompts records every call that reached a host."""

    NOLOC = ta.RetryContextTests.NOLOC  # exits 1 while src/mod.py contains BAD
    ODD = "import sys\nprint('zzz: nothing here says what is wrong')\nsys.exit(3)\n"
    PASSING = "import sys\nsys.exit(0)\n"

    def setUp(self):
        super().setUp()
        for name, text in (("noloc.py", self.NOLOC), ("odd.py", self.ODD), ("ok.py", self.PASSING)):
            write(os.path.join(self.trusted, name), text)

    def spec_with(self, verify, required, context=None, mutate_profile=None):
        profile = make_profile(verify, required_checks=required)
        if mutate_profile:
            mutate_profile(profile)
        path = os.path.join(self.trusted, "profile.json")
        with open(path, "w") as handle:
            json.dump(profile, handle)
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(path))))
        spec = self.box.spec("run-1", checks={"profile": path, "profileDigest": digest, "outputRoot": self.outputs},
                             steps={"implement": {"prompt": "fix add()", "writeScope": ["src/*"]}, "review": {"mode": "conditional"}})
        spec.pop("verify", None)
        spec["context"] = dict({"files": ["src/mod.py"]}, **(context or {}))
        return spec

    def run_with(self, spec, scenario):
        prompts = []
        controller = ctl.Controller(self.box.state, fakehost.make_factory(scenario, prompts=prompts), real_hosts_allowed=True)
        return controller, prompts, controller.run(spec)

    def script(self, *writes):
        return {"roles": {"implementer": [{"result": "done", "writes": {"src/mod.py": w}} for w in writes], "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS"}]}}

    def check_of(self, script):
        return {"id": "lint", "argv": ["python", os.path.join(self.trusted, script)], "produces": "check"}


class ZeroCallTests(WorkflowBase):
    """A profile or spec that cannot work stops the run with ZERO host calls and no ledger."""

    def assert_no_call_and_no_ledger(self, prompts):
        self.assertEqual(prompts, [])
        self.assertFalse(os.path.exists(os.path.join(self.box.state, "run-1")))

    def test_a_missing_executable_stops_the_run_before_any_call(self):
        missing = {"id": "lint", "argv": ["nonexistent-tool", "x"], "produces": "check"}
        spec = self.spec_with([UNIT, missing], ("unit-tests", "lint"), mutate_profile=lambda p: p["commands"]["allowedExecutables"].append("nonexistent-tool"))
        _, prompts, out = self.run_with(spec, self.script(GOOD_SRC))
        self.assertEqual((out["state"], out["reasons"], out.get("refused")), ("BLOCKED", ["PREFLIGHT_FAILED"], True))
        self.assertEqual([(d["id"], d["code"]) for d in out["detail"]], [("lint", "EXECUTABLE_NOT_FOUND")])
        self.assert_no_call_and_no_ledger(prompts)

    def test_a_missing_working_directory_stops_the_run_before_any_call(self):
        bad = dict(self.check_of("ok.py"), cwd="no/such/dir")
        _, prompts, out = self.run_with(self.spec_with([UNIT, bad], ("unit-tests", "lint")), self.script(GOOD_SRC))
        self.assertEqual([(d["id"], d["code"]) for d in out["detail"]], [("lint", "CWD_NOT_A_DIRECTORY")])
        self.assert_no_call_and_no_ledger(prompts)

    def test_the_ah12_profile_is_refused_when_it_is_loaded_and_no_call_is_made(self):
        broken = {"id": "lint", "argv": ["python", AH12_ARGV_ELEMENT], "produces": "check"}
        prompts = []
        path = os.path.join(self.trusted, "profile.json")
        profile = make_profile([UNIT, broken], required_checks=("unit-tests", "lint"))
        with open(path, "w") as handle:
            json.dump(profile, handle)
        self.assertIn(b"\\u0007", read_bytes(path))
        with self.assertRaises(InputError) as caught:
            prof.validate_profile(jsonutil.loads(read_bytes(path)))
        self.assertIn("CONTROL_CHARACTER_IN_ARGV", str(caught.exception))
        self.assertEqual(prompts, [])

    def test_a_missing_context_file_a_cut_file_and_a_full_pack_are_found_before_any_call(self):
        for context, code in (({"files": ["docs/does-not-exist.md"]}, "CONTEXT_FILE_MISSING"),
                              ({"files": ["src/mod.py"], "maxFileBytes": 1000, "maxBytes": 40000}, "CONTEXT_FILE_TRUNCATED"),
                              ({"files": ["src/mod.py", "src/big.py"], "maxBytes": 3000, "maxFileBytes": 2500}, "CONTEXT_PACK_SIZE_LIMIT")):
            with self.subTest(code):
                write(os.path.join(self.project, "src", "mod.py"), "X = 1\n" * (400 if code == "CONTEXT_FILE_TRUNCATED" else 100))
                write(os.path.join(self.project, "src", "big.py"), "Y = 2\n" * 400)
                spec = self.spec_with([UNIT, self.check_of("ok.py")], ("unit-tests", "lint"), context=context)
                _, prompts, out = self.run_with(spec, self.script(GOOD_SRC))
                self.assertIn(code, [d["code"] for d in out["detail"]])
                self.assert_no_call_and_no_ledger(prompts)

    def test_a_file_the_step_is_meant_to_create_may_be_missing_from_the_context(self):
        spec = self.spec_with([UNIT, self.check_of("ok.py")], ("unit-tests", "lint"), context={"files": ["src/mod.py", "src/new_module.py"]})
        self.assertEqual(ctl.Controller(self.box.state, fakehost.make_factory(self.script(GOOD_SRC))).preflight(ctl.load_spec(spec)), [])


class RetryPolicyTests(WorkflowBase):
    """What the controller does when the checks fail for a reason it can or cannot classify."""

    def host_calls(self):
        return [e["data"] for e in self.box.events() if e["type"] == "host_call"]

    def test_a_check_that_cannot_be_started_costs_one_call_and_no_retry_and_never_completes(self):
        text_file = os.path.join(self.trusted, "not-a-program.exe" if os.name == "nt" else "not-a-program")
        write(text_file, "this is text, not a program\n")
        # the preflight sees a runnable profile; only when the checks start does the operating system refuse the program (a spawn failure decided by the runner)
        spawn_fail = {"id": "lint", "argv": ["python", "x"], "produces": "check"}
        spec = self.spec_with([UNIT, spawn_fail], ("unit-tests", "lint"))
        original = runner.run_checks

        def patched(commands, *a, **kw):
            for c in commands:
                if c["id"] == "lint":
                    c["argv"] = [text_file] + c["argv"][1:]
            return original(commands, *a, **kw)

        with mock.patch.object(runner, "run_checks", patched):
            controller, prompts, out = self.run_with(spec, self.script(GOOD_SRC, GOOD_SRC))
        self.assertEqual(out["state"], "FAILED")
        self.assertIn("CHECK_CONFIGURATION_ERROR", out["reasons"])
        self.assertTrue(any(r.startswith("lint:SPAWN_FAILED") or r.startswith("lint:EXECUTABLE_NOT_FOUND") for r in out["reasons"]), out["reasons"])
        self.assertEqual([role for role, _ in prompts], ["implementer"])  # exactly one host call, no retry
        self.assertEqual(out["retries"], 0)

    def test_a_real_code_failure_is_still_retried_once_and_can_complete(self):
        spec = self.spec_with([UNIT, self.check_of("noloc.py")], ("unit-tests", "lint"))
        write(os.path.join(self.project, "src", "mod.py"), BAD_SRC)
        _, prompts, out = self.run_with(spec, self.script("def add(a, b):\n    # BAD marker\n    return a - b\n", GOOD_SRC))
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))
        self.assertEqual([role for role, _ in prompts].count("implementer"), 2)

    def test_an_unclassifiable_failure_is_neither_blocked_as_configuration_nor_hidden(self):
        spec = self.spec_with([UNIT, self.check_of("odd.py")], ("unit-tests", "lint"))
        _, prompts, out = self.run_with(spec, self.script(GOOD_SRC, GOOD_SRC))
        self.assertEqual(out["state"], "FAILED")
        self.assertNotIn("CHECK_CONFIGURATION_ERROR", out["reasons"])  # nothing proves a configuration fault, so none is claimed
        self.assertIn("REQUIRED_CHECK_FAILED", out["reasons"])  # and the failure is not hidden or turned into a pass
        retry_feedback = [p for role, p in prompts if role == "implementer"][1]
        self.assertIn("class UNKNOWN", retry_feedback)  # the feedback says the class is unknown instead of guessing one

    def test_a_failure_is_never_completed_by_skipping_the_check(self):
        spec = self.spec_with([UNIT, self.check_of("odd.py")], ("unit-tests", "lint"))
        _, _, out = self.run_with(spec, self.script(GOOD_SRC, GOOD_SRC))
        self.assertNotEqual(out["state"], "COMPLETED")


if __name__ == "__main__":
    unittest.main()
