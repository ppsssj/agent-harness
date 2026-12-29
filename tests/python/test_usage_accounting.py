"""AH-10: usage accounting keeps every source, never merges or corrects them, and keeps UNKNOWN unknown."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "examples", "ah04"))
import sandbox as sb  # noqa: E402,F401  (puts the tools directory, or the mutated copy during the mutation check, on the path)
from agent_harness import telemetry  # noqa: E402
from agent_harness.workflow import usage_report  # noqa: E402

RUN = {"input_tokens": 2, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 50, "output_tokens": 5}


def normalize(model_usage, run_usage=RUN):
    event = {"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "session_id": "sess-1", "result": "x", "total_cost_usd": 0.01, "modelUsage": {"m": model_usage}}
    if run_usage is not None:
        event["usage"] = run_usage
    return telemetry.normalize(json.dumps(event).encode("utf-8"), "claude-json", run_id="r", agent_role="implementer", execution_mode="subscription-cli")


MATCH = {"inputTokens": 2, "outputTokens": 5, "cacheReadInputTokens": 100, "cacheCreationInputTokens": 50}
CUMULATIVE = {"inputTokens": 4, "outputTokens": 9, "cacheReadInputTokens": 300, "cacheCreationInputTokens": 80}


def report(record, partial=None):
    data = {"executionStatus": "SUCCEEDED", "step": "implement", "role": "implementer", "host": "claude-code", "telemetry": record, "durationMs": 1}
    if partial:
        data["partialUsage"] = partial
    return usage_report.usage_report([{"seq": 1, "type": "host_call", "data": data}])


class SourcesTests(unittest.TestCase):
    def test_agreeing_sources_leave_the_result_shape_exactly_as_it_was(self):
        record = normalize(MATCH)
        self.assertNotIn("usageSources", record["source"])  # compatibility: only a disagreement adds a field
        self.assertEqual(record["warnings"], [])

    def test_a_cumulative_model_usage_keeps_both_figures_and_corrects_neither(self):
        record = normalize(CUMULATIVE)
        sources = record["source"]["usageSources"]
        self.assertFalse(sources["agree"])
        self.assertEqual((sources["modelUsageInputTokens"], sources["runUsageInputTokens"]), (384, 152))
        self.assertEqual(record["totalInputTokens"]["value"], 384)  # the host's modelUsage figure is still what is reported as the call's usage
        self.assertIn("MODEL_USAGE_EXCEEDS_RUN_USAGE", record["warnings"])

    def test_a_model_usage_below_the_run_usage_is_flagged_too(self):
        record = normalize({"inputTokens": 1, "outputTokens": 5, "cacheReadInputTokens": 10, "cacheCreationInputTokens": 5})
        self.assertIn("MODEL_USAGE_BELOW_RUN_USAGE", record["warnings"])
        self.assertFalse(record["source"]["usageSources"]["agree"])

    def test_without_a_run_usage_there_is_nothing_to_compare_and_nothing_is_invented(self):
        record = normalize(MATCH, run_usage=None)
        self.assertNotIn("usageSources", record["source"])
        self.assertNotIn("MODEL_USAGE_EXCEEDS_RUN_USAGE", record["warnings"])


class ReportTests(unittest.TestCase):
    def test_the_report_counts_disagreeing_calls_and_gives_the_per_run_figure_separately(self):
        out = report(normalize(CUMULATIVE))
        row = out["calls"][0]
        self.assertFalse(row["usageSourcesAgree"])
        self.assertEqual(row["perRunKnownTokens"], 157)
        self.assertEqual(row["knownTokens"], 393)  # totals are unchanged: 384 + 9
        self.assertEqual(out["totals"]["knownTokens"], 393)
        self.assertEqual(out["totals"]["usageSourceDisagreementCalls"], 1)
        self.assertEqual(row["sessionId"], None)  # not in the slim record of this synthetic call: absent, not guessed

    def test_a_matching_call_is_not_counted_as_a_disagreement(self):
        out = report(normalize(MATCH))
        self.assertEqual(out["totals"]["usageSourceDisagreementCalls"], 0)
        self.assertIsNone(out["calls"][0]["perRunKnownTokens"])  # shown only where the sources differ
        self.assertIsNone(out["calls"][0]["usageSourcesAgree"])

    def test_an_interrupted_call_stays_unknown_and_its_partial_observation_is_not_counted_as_known(self):
        unknown_tel = {"inputTokens": {"status": "UNKNOWN"}, "cachedInputTokens": {"status": "UNKNOWN"}, "cacheWriteTokens": {"status": "UNKNOWN"},
                       "outputTokens": {"status": "UNKNOWN"}, "totalInputTokens": {"status": "UNKNOWN"}}
        out = report(unknown_tel, partial={"observedInputSideTokens": 9000, "responsesObserved": 2, "basis": "STREAM_LOWER_BOUND_OUTPUT_UNKNOWN"})
        self.assertEqual(out["totals"]["unknownUsageCalls"], 1)
        self.assertEqual(out["totals"]["knownTokens"], 0)
        self.assertEqual(out["totals"]["partialObservedInputSideTokens"], 9000)


if __name__ == "__main__":
    unittest.main()
