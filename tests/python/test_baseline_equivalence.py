"""AH-18: with every new budget field off, budget decisions equal the frozen baseline (git tag harness-baseline-b-72f19e9). Skipped when the tag is not available."""
import itertools
import os
import subprocess
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
from agent_harness.workflow import budget as new  # noqa: E402

TAG = "harness-baseline-b-72f19e9"
ROOT = os.path.join(HERE, "..", "..")


def call(step, total, status="MEASURED", partial=None):
    f = lambda v: {"status": status, "value": v}
    c = {"step": step, "telemetry": {"totalInputTokens": f(total), "outputTokens": f(10), "inputTokens": f(1), "cachedInputTokens": f(total - 1), "cacheWriteTokens": f(0)}}
    if partial:
        c["partialUsage"] = {"observedInputSideTokens": partial}
    return c


class BaselineEquivalence(unittest.TestCase):
    def test_decisions_match_the_frozen_baseline(self):
        done = subprocess.run(["git", "-C", ROOT, "show", TAG + ":tools/agent_harness/workflow/budget.py"], capture_output=True, text=True)
        if done.returncode:
            self.skipTest("baseline tag not available")
        old = types.ModuleType("agent_harness.workflow.budget_old")
        old.__package__ = "agent_harness.workflow"
        exec(compile(done.stdout, "baseline-budget", "exec"), old.__dict__)
        hist = [[], [call("implement", 30000)], [call("implement", 300000)], [call("implement", 1, "UNKNOWN", 295285)], [call("plan", 5000), call("implement", 90000)]]
        count = 0
        for mt, enf, unk, steps, h, step, pb in itertools.product([None, 150000, 250000], [False, True], ["block", "allow"], [{}, {"implement": 50000}], hist,
                                                                  ["plan", "implement", "review"], [None, 5000, 60000]):
            cfg = {"maxTokens": mt, "enforceStreamInput": enf, "onUnknownUsage": unk, "stepMaxTokens": steps, "maxPromptBytes": 40000}
            bo, bn = old.parse_budget(cfg), new.parse_budget(cfg)
            self.assertEqual(old.call_input_cap(bo, h), new.call_input_cap(bn, h, step), (cfg, step))
            self.assertEqual(old.check_before_call(bo, 1, 1000, h, 60, step=step, prompt_bytes=pb), new.check_before_call(bn, 1, 1000, h, 60, step=step, prompt_bytes=pb), (cfg, step))
            count += 1
        self.assertEqual(count, 1080)


if __name__ == "__main__":
    unittest.main()
