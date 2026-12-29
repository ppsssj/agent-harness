"""AH-07A: deterministic fixers (formatters), structured retry feedback, and token-usage accounting.

All offline: scripted fake hosts and small fixture projects. No AI call is made.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))

import sandbox as sb  # noqa: E402
from agent_harness import jsonutil, profile as prof, runner, telemetry  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import budget as bud  # noqa: E402
from test_runner import BAD_SRC, GOOD_SRC, UNIT, make_profile, make_project, read_bytes, write  # noqa: E402

DIRTY_SRC = "def add(a, b):\n    return a + b   \n"
FMT = "import sys\nfor name in sys.argv[1:]:\n    text = open(name, encoding='utf-8').read()\n    open(name, 'w', encoding='utf-8', newline='\\n').write('\\n'.join(l.rstrip() for l in text.split('\\n')))\n"
FMT_CHECK = ("import sys\nbad = [n for n in sys.argv[1:] if any(l != l.rstrip() for l in open(n, encoding='utf-8').read().split('\\n'))]\n"
             "for n in bad:\n    print('error: trailing whitespace in ' + n)\nsys.exit(1 if bad else 0)\n")
SNEAKY = "import sys\nopen('NOTES.txt', 'w').write('written by a fixer')\n" + FMT


class FixerBase(unittest.TestCase):
    def setUp(self):
        self.box = sb.Sandbox("ah07-")
        self.addCleanup(self.box.close)
        self.project = self.box.project
        make_project(self.project, src=BAD_SRC)
        self.trusted = os.path.join(self.box.root, "trusted")
        self.outputs = os.path.join(self.box.root, "evidence-out")
        os.makedirs(self.trusted)
        for name, text in (("fmt.py", FMT), ("fmtcheck.py", FMT_CHECK), ("sneaky.py", SNEAKY)):
            write(os.path.join(self.trusted, name), text)

    def profile(self, fixer_script="fmt.py", with_fixer=True):
        fmtcheck = os.path.join(self.trusted, "fmtcheck.py")
        verify = [UNIT, {"id": "format", "argv": ["python", fmtcheck, "src/mod.py"], "produces": "check"}]
        p = make_profile(verify, required_checks=("unit-tests", "format"))
        if with_fixer:
            p["commands"]["fix"] = [{"id": "formatter", "argv": ["python", os.path.join(self.trusted, fixer_script), "{files}"], "timeoutSeconds": 30}]
        path = os.path.join(self.trusted, "profile.json")
        with open(path, "w") as handle:
            json.dump(p, handle)
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(path))))
        return path, digest

    def spec(self, run_id="run-1", with_fixer=True, fixer_script="fmt.py", **over):
        path, digest = self.profile(fixer_script, with_fixer)
        spec = self.box.spec(run_id, checks={"profile": path, "profileDigest": digest, "outputRoot": self.outputs},
                             steps={"implement": {"prompt": "fix add()", "writeScope": ["src/*"]}, "review": {"mode": "conditional"}})
        spec.pop("verify", None)
        spec.update(over)
        return spec

    @staticmethod
    def script(*sources, claim="I fixed it and ran every test, all green"):
        return {"roles": {"implementer": [{"result": claim, "writes": {"src/mod.py": src}} for src in sources],
                          "reviewer": [{"result": "ok\nVERDICT: NO_BLOCKING_FINDINGS"}]}}

    def types(self):
        return [e["type"] for e in self.box.events()]


class FixerTests(FixerBase):
    def test_a_formatting_only_difference_is_fixed_by_the_trusted_program_not_the_agent(self):
        out = self.box.controller(self.script(DIRTY_SRC)).run(self.spec())
        self.assertEqual((out["state"], out["agentCalls"], out["retries"]), ("COMPLETED", 2, 0))
        fixed = [e["data"] for e in self.box.events() if e["type"] == "fixers_finished"]
        self.assertEqual(len(fixed), 1)
        self.assertEqual(fixed[0]["changed"], ["src/mod.py"])
        self.assertEqual(fixed[0]["outside"], [])
        self.assertEqual(read_bytes(os.path.join(self.project, "src", "mod.py")).decode("utf-8"), GOOD_SRC)
        self.assertLess(self.types().index("fixers_finished"), self.types().index("checks_started"))

    def test_without_a_fixer_the_same_change_fails_the_format_check(self):
        out = self.box.controller(self.script(DIRTY_SRC, DIRTY_SRC)).run(self.spec(with_fixer=False))
        self.assertEqual(out["state"], "FAILED")
        self.assertNotIn("fixers_started", self.types())
        checks = [e["data"] for e in self.box.events() if e["type"] == "checks_finished"][0]
        self.assertEqual({c["id"]: c["status"] for c in checks["commands"]}, {"unit-tests": "PASS", "format": "FAIL"})

    def test_a_fixer_cannot_make_a_wrong_change_pass(self):
        out = self.box.controller(self.script(BAD_SRC, BAD_SRC)).run(self.spec())
        self.assertEqual(out["state"], "FAILED")  # formatting does not fix a wrong result; the tests still decide

    def test_a_fixer_that_writes_outside_the_scope_stops_the_run(self):
        out = self.box.controller(self.script(DIRTY_SRC)).run(self.spec(fixer_script="sneaky.py"))
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("FIXER_WROTE_OUTSIDE_SCOPE", out["reasons"])
        self.assertNotIn("checks_started", self.types())
        done = [e["data"] for e in self.box.events() if e["type"] == "fixers_finished"][0]
        self.assertEqual(done["outside"], ["NOTES.txt"])

    def test_the_fixer_does_not_run_again_without_a_new_implementation(self):
        out = self.box.controller(self.script(DIRTY_SRC)).run(self.spec())
        self.assertEqual(out["state"], "COMPLETED")
        self.assertEqual(self.types().count("fixers_started"), 1)

    def test_fixer_definition_is_validated(self):
        base = {"allowedExecutables": ["python"], "verify": [UNIT]}
        good = {"id": "f", "argv": ["python", "x.py", "{files}"]}
        self.assertEqual(len(runner.validate_fixers(dict(base, fix=[good]))), 1)
        for bad in ({"id": "f", "argv": ["python", "x.py"]},                      # no file token
                    {"id": "f", "argv": ["python", "{files}", "{files}"]},         # token twice
                    {"id": "f", "argv": ["{files}", "x"]},                         # token as the program
                    {"id": "f", "argv": ["node", "x.js", "{files}"]},              # executable not allowed
                    {"id": "unit-tests", "argv": ["python", "x.py", "{files}"]},   # id collides with a verification command
                    {"id": "f", "argv": ["python", "x.py", "{files}"], "shell": True},
                    {"id": "f", "argv": ["python", "x.py", "{files}"], "cwd": "../out"}):
            with self.assertRaises(InputError, msg=str(bad)):
                runner.validate_commands(dict(base, fix=[bad]))

    def test_unsafe_file_names_are_never_passed_to_a_fixer(self):
        fixer = runner.validate_fixers({"allowedExecutables": ["python"], "fix": [{"id": "f", "argv": ["python", os.path.join(self.trusted, "fmt.py"), "{files}"]}]})[0]
        out = os.path.join(self.box.root, "fixout")
        record = runner.run_fixer(fixer, self.project, ["--help", "../x", "/etc/passwd", "src/missing.py", "src/mod\n.py"], out)
        self.assertEqual((record["status"], record["reasons"]), ("NOT_RUN", ["NO_FILES"]))
        self.assertFalse(os.path.exists(out))


class RetryFeedbackTests(FixerBase):
    def test_retry_gets_the_failed_check_facts_and_error_lines_but_no_model_claims(self):
        prompts = []
        out = self.box.controller(self.script(DIRTY_SRC, GOOD_SRC), prompts=prompts).run(self.spec(with_fixer=False))
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))
        implementer = [p for role, p in prompts if role == "implementer"]
        self.assertEqual(len(implementer), 2)
        first, second = implementer
        self.assertNotIn("FAILED CHECKS", first)
        self.assertIn("FAILED CHECKS", second)
        self.assertIn("- format: FAIL (exit 1, class UNKNOWN)", second)
        self.assertIn("error: trailing whitespace in src/mod.py", second)
        self.assertNotIn("unit-tests", second.split("FAILED CHECKS")[1])  # a passing check is not repeated
        self.assertIn("src/mod.py", second.split("Files changed by the previous attempt")[1])
        self.assertNotIn("all green", second)  # the previous model's own claim is never fed back

    def test_feedback_is_bounded_and_uses_only_the_checks_own_logs(self):
        logs = os.path.join(self.box.root, "logs")
        os.makedirs(logs)
        write(os.path.join(logs, "lint.stdout.log"), "\n".join("src/a%d.ts: error no-unused-vars" % i for i in range(100)) + "\nnoise\n")
        write(os.path.join(logs, "lint.stderr.log"), "")
        item = runner.summarize_failure({"id": "lint", "status": "FAIL", "reasons": ["NONZERO_EXIT"], "exitCode": 1, "parsed": None}, logs)
        self.assertLessEqual(len(item["lines"]), 12)
        self.assertTrue(all("error" in ln for ln in item["lines"]))
        write(os.path.join(logs, "quiet.stdout.log"), "one\ntwo\nthree\n")
        quiet = runner.summarize_failure({"id": "quiet", "status": "FAIL", "reasons": [], "exitCode": 2, "parsed": None}, logs)
        self.assertEqual(quiet["lines"], ["one", "two", "three"])  # no error-looking line: the tail is used


class TokenAccountingTests(FixerBase):
    FIXTURE = os.path.join(HERE, "..", "..", "examples", "ah07", "p3a_implementer_result.json")

    def record(self, text=None):
        raw = text if text is not None else read_bytes(self.FIXTURE).decode("utf-8")
        return telemetry.normalize(raw.encode("utf-8"), fmt="claude-json", run_id="p3a-1-run-1", agent_role="implementer", execution_mode="subscription-cli")

    def test_the_real_p3a_call_adds_up_to_266314_from_four_parts(self):
        rec = self.record()
        self.assertEqual(rec["model"]["value"], "claude-sonnet-5-5")
        usage = bud.usage_from_calls([{"telemetry": rec}], bud.parse_budget({"maxTokens": 150000}))
        self.assertEqual(usage["tokenParts"], {"inputTokens": 18, "cachedInputTokens": 209499, "cacheWriteTokens": 37611, "outputTokens": 19186})
        self.assertEqual(usage["tokensKnown"], 266314)
        self.assertEqual(sum(usage["tokenParts"].values()), usage["tokensKnown"])  # no part is missing or counted twice

    def test_a_repeated_result_event_is_not_counted_twice(self):
        one = read_bytes(self.FIXTURE).decode("utf-8")
        compact = json.dumps(json.loads(one))
        rec = self.record(compact + "\n" + compact + "\n")
        self.assertEqual(rec["totalInputTokens"]["value"], 247128)
        self.assertEqual(rec["outputTokens"]["value"], 19186)

    def test_the_budget_stop_records_where_the_tokens_went(self):
        script = self.script(DIRTY_SRC, GOOD_SRC)
        script["roles"]["implementer"][0].update(usage={"input": 100, "output": 50, "cacheRead": 900, "cacheWrite": 200}, cost="0.01")
        spec = self.spec(with_fixer=False)
        spec["budget"] = {"maxAgentCalls": 4, "maxRetries": 1, "maxTokens": 1000, "onUnknownUsage": "allow"}
        out = self.box.controller(script).run(spec)
        self.assertEqual((out["state"], out["reasons"]), ("BLOCKED", ["TOKEN_BUDGET_EXHAUSTED"]))
        blocked = [e["data"] for e in self.box.events() if e["type"] == "budget_blocked"][0]
        self.assertEqual(blocked["tokenParts"], {"inputTokens": 100, "cachedInputTokens": 900, "cacheWriteTokens": 200, "outputTokens": 50})
        self.assertEqual(blocked["tokensKnown"], 1250)


if __name__ == "__main__":
    unittest.main()
