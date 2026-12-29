"""AH-09: the session-reuse experiment path, run end to end against a mock host executable. No AI call."""
import json
import os
import shutil
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
for extra in ("tools", os.path.join("examples", "ah09"), os.path.join("examples", "ah09", "session"), os.path.join("examples", "ah08")):
    sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", extra)))

import budget_ledger  # noqa: E402
import fixture  # noqa: E402
import session_experiment as se  # noqa: E402

WEAK = ("import re\n\n\ndef parse_duration(text):\n    m = re.fullmatch(r'(?:(\\d+)h)?(?:(\\d+)m)?(?:(\\d+)s)?', text)\n    if not m or not text:\n        raise ValueError('bad')\n"
        "    h, mi, s = (int(x or 0) for x in m.groups())\n    return h * 3600 + mi * 60 + s\n")
GOOD = ("import re\n\nUNITS = {'d': 86400, 'h': 3600, 'm': 60, 's': 1}\n\n\ndef parse_duration(text):\n    body = text.strip().lower()\n"
        "    if not body or not re.fullmatch(r'(?:\\d+[dhms])+', body):\n        raise ValueError('invalid duration: ' + text)\n"
        "    return sum(int(n) * UNITS[u] for n, u in re.findall(r'(\\d+)([dhms])', body))\n")


def stream(session, fresh, read, write, out, total_cost, cumulative=None):
    """One assistant response plus the result event; `cumulative` makes the result report more than this run's responses (a resumed call)."""
    total = cumulative or {"fresh": fresh, "read": read, "write": write, "out": out}
    resp = {"type": "assistant", "message": {"id": "msg_" + session + str(read), "content": [{"type": "tool_use", "id": "t1", "name": "Write", "input": {}}],
                                              "usage": {"input_tokens": fresh, "cache_read_input_tokens": read, "cache_creation_input_tokens": write, "output_tokens": 5}}}
    res = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 2, "session_id": session, "result": "wrote it", "total_cost_usd": total_cost,
           "usage": {"input_tokens": total["fresh"], "cache_read_input_tokens": total["read"], "cache_creation_input_tokens": total["write"], "output_tokens": total["out"]},
           "modelUsage": {"claude-sonnet-5-5": {"inputTokens": total["fresh"], "outputTokens": total["out"], "cacheReadInputTokens": total["read"], "cacheCreationInputTokens": total["write"]}}}
    return [json.dumps(resp), json.dumps(res)]


class SessionExperimentTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ah09-")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.mock = os.path.join(self.root, "mock")
        os.makedirs(self.mock)
        self.ledger = os.path.join(self.root, "ledger.json")

    def scenario(self, name, files, lines, record=True):
        data = {"emit_lines": lines, "emit_interval": 0.0, "write": files}
        if record:
            data["record_argv"] = os.path.join(self.mock, name + ".argv.json")
        with open(os.path.join(self.mock, name + ".json"), "w", encoding="utf-8") as handle:
            json.dump(data, handle)

    def argv(self, name):
        with open(os.path.join(self.mock, name + ".argv.json"), encoding="utf-8") as handle:
            return json.load(handle)["argv"]

    def standard(self, s1_prep=WEAK, s2_retry_files=None):
        self.scenario("S1-prep", {"src/dur.py": s1_prep}, stream("sess-s1", 2, 3807, 4000, 300, 0.02))
        self.scenario("S1-retry", {"src/dur.py": GOOD}, stream("sess-s1-new", 2, 3807, 6000, 800, 0.03))
        self.scenario("S2-prep", {"src/dur.py": WEAK}, stream("sess-s2", 2, 3807, 4000, 300, 0.02))
        # the resumed call's result reports the whole conversation, earlier turns included
        self.scenario("S2-retry", s2_retry_files or {"src/dur.py": GOOD}, stream("sess-s2", 2, 8000, 800, 100, 0.03, cumulative={"fresh": 4, "read": 11807, "write": 4800, "out": 400}))

    def run_it(self):
        return se.run(os.path.join(self.root, "base"), self.ledger, self.mock)

    def test_both_arms_run_with_the_right_flags_and_are_measured_apart(self):
        self.standard()
        out = self.run_it()
        self.assertEqual((out["callsMade"], out["arms"]["S1"]["outcome"], out["arms"]["S2"]["outcome"]), (4, "FIXED", "FIXED"))
        self.assertEqual(out["arms"]["S1"]["afterPrep"]["statuses"], {"visible-tests": "PASS", "requirements": "FAIL"})  # the failure is the intended one
        self.assertEqual(set(out["arms"]["S2"]["afterRetry"]["statuses"].values()), {"PASS"})
        flags = {n: self.argv(n) for n in ("S1-prep", "S1-retry", "S2-prep", "S2-retry")}
        self.assertNotIn("--no-session-persistence", flags["S1-prep"])  # both preps keep their session, by the same procedure
        self.assertNotIn("--no-session-persistence", flags["S2-prep"])
        self.assertIn("--no-session-persistence", flags["S1-retry"])    # the fresh session is not kept
        self.assertNotIn("--resume", flags["S1-retry"])
        self.assertEqual(flags["S2-retry"][flags["S2-retry"].index("--resume") + 1], "sess-s2")  # resumed from the id the prep reported, only here
        for name in ("S1-prep", "S1-retry", "S2-prep"):
            self.assertNotIn("--resume", flags[name])
        for name, argv in flags.items():  # the sandboxing flags are the harness adapter's own, in every call
            self.assertEqual(argv[argv.index("--tools") + 1], "Read,Grep,Glob,Edit,Write", name)
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "acceptEdits", name)
            self.assertIn("--strict-mcp-config", argv, name)
            self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json", name)
        s1, s2 = out["arms"]["S1"]["retry"], out["arms"]["S2"]["retry"]
        self.assertFalse(s1["resultUsageCoversMoreThanThisRun"])
        self.assertTrue(s2["resultUsageCoversMoreThanThisRun"])  # the figure that must not be read as the retry's own cost
        self.assertEqual((s2["streamInputSum"], s2["hostTotalInput"]), (8802, 16611))
        self.assertTrue(out["arms"]["S1"]["scopeRespected"] and out["arms"]["S2"]["scopeRespected"])
        self.assertEqual(budget_ledger.load(self.ledger)["calls"], 4)

    def test_the_retry_prompts_differ_exactly_by_the_context_each_arm_carries(self):
        self.standard()
        self.run_it()
        s1 = fixture.retry_prompt("S1", "FEEDBACK", "SOURCE_TEXT")
        s2 = fixture.retry_prompt("S2", "FEEDBACK", None)
        self.assertIn("SOURCE_TEXT", s1)
        self.assertIn(fixture.SHORT_TASK, s1)
        self.assertNotIn("SOURCE_TEXT", s2)
        self.assertTrue(s1.endswith(s2))  # the new facts are identical in both

    def test_an_arm_whose_first_attempt_already_passes_is_inconclusive_and_spends_no_retry_call(self):
        self.standard(s1_prep=GOOD)
        out = self.run_it()
        self.assertEqual(out["arms"]["S1"]["outcome"], "INCONCLUSIVE_NO_FAILURE_TO_REPAIR")
        self.assertNotIn("retry", out["arms"]["S1"])
        self.assertEqual(out["callsMade"], 3)

    def test_a_retry_that_edits_outside_its_scope_is_not_a_fix(self):
        self.standard(s2_retry_files={"src/dur.py": GOOD, "tests/test_dur.py": "# tampered\n"})
        out = self.run_it()
        self.assertEqual(out["arms"]["S2"]["outcome"], "NOT_FIXED")
        self.assertIn("tests/test_dur.py", out["arms"]["S2"]["retry"]["policyViolations"])

    def test_the_shared_budget_stops_the_call_before_it_starts(self):
        self.standard()
        budget_ledger.record(self.ledger, "earlier", 449500)  # 500 tokens left: less than a call may start with
        out = self.run_it()
        self.assertEqual(out["arms"]["S1"]["prep"]["blocked"], "TOKEN_BUDGET_EXHAUSTED")
        self.assertEqual(out["callsMade"], 0)
        unknown = os.path.join(self.root, "unknown.json")
        budget_ledger.record(unknown, "earlier call", None)
        self.assertEqual(budget_ledger.may_start(unknown), (False, "A_PREVIOUS_CALL_HAD_UNKNOWN_USAGE"))  # UNKNOWN blocks, never counts as zero

    def test_the_frozen_requirements_check_fails_a_plausible_first_attempt_and_passes_a_complete_one(self):
        self.standard()
        out = self.run_it()
        self.assertEqual(out["arms"]["S1"]["afterPrep"]["statuses"]["requirements"], "FAIL")
        self.assertIsNotNone(out["arms"]["S1"]["afterPrep"]["feedback"])
        self.assertIn("invalid duration", out["arms"]["S1"]["afterPrep"]["feedback"])  # the failure output names the exact message the hidden check expects
        self.assertEqual(out["arms"]["S1"]["afterRetry"]["statuses"]["requirements"], "PASS")


class ResumedUsageTests(unittest.TestCase):
    """A resumed session's modelUsage covers the whole conversation; the normalizer says so instead of silently counting it as this call's own."""

    BASE = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "session_id": "s", "result": "x", "total_cost_usd": 0.01,
            "usage": {"input_tokens": 2, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 50, "output_tokens": 5}}

    def normalize(self, model_usage):
        from agent_harness import telemetry
        event = dict(self.BASE, modelUsage={"m": model_usage})
        return telemetry.normalize(json.dumps(event).encode("utf-8"), "claude-json", run_id="r", agent_role="implementer", execution_mode="subscription-cli")

    def test_a_call_whose_model_usage_matches_its_own_usage_has_no_warning(self):
        record = self.normalize({"inputTokens": 2, "outputTokens": 5, "cacheReadInputTokens": 100, "cacheCreationInputTokens": 50})
        self.assertNotIn("MODEL_USAGE_EXCEEDS_RUN_USAGE", record["warnings"])

    def test_a_larger_model_usage_is_flagged_and_the_values_are_not_silently_changed(self):
        record = self.normalize({"inputTokens": 4, "outputTokens": 9, "cacheReadInputTokens": 300, "cacheCreationInputTokens": 80})
        self.assertIn("MODEL_USAGE_EXCEEDS_RUN_USAGE", record["warnings"])
        self.assertEqual(record["totalInputTokens"]["value"], 384)  # reported as the host's modelUsage says; the warning is the signal


if __name__ == "__main__":
    unittest.main()
