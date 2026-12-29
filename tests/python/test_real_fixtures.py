"""Sanitized minimal output captured from ONE real run of each host (AH-03 pilot, 2026-12-29).

Claude Code 2.1.330 and codex-cli 0.177.4, subscription login, isolated empty directory, prompt
'Reply with exactly the single word: PONG'. Identifiers were replaced; numbers and field names are as
observed. Two runs prove very little: they show the documented fields exist, not how other runs behave.
"""
import os
import tempfile
import shutil
import unittest

import builders as b
from agent_harness import telemetry
from agent_harness.hosts import contract as c
from agent_harness.hosts.fake import FakeAdapter, Scenario

REAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "examples", "ah03", "real")


def read(name):
    with open(os.path.join(REAL, name), "rb") as handle:
        return handle.read()


class RealClaudeOutput(unittest.TestCase):
    def setUp(self):
        self.record = telemetry.normalize(read("claude-result.sanitized.json"), "auto", execution_mode="subscription-cli")

    def test_tokens_match_the_observed_values(self):
        r = self.record
        self.assertEqual((r["provider"], r["host"], r["completeness"], r["usageScope"]), ("anthropic", "claude-code", "COMPLETE", "whole_tree"))
        self.assertEqual(r["inputTokens"], {"status": "MEASURED", "value": 2})
        self.assertEqual(r["cachedInputTokens"]["value"], 649)
        self.assertEqual(r["cacheWriteTokens"]["value"], 2356)
        self.assertEqual(r["outputTokens"]["value"], 5)
        self.assertEqual(r["reasoningTokens"], {"status": "MEASURED", "value": 0})  # modelUsage.thinkingTokens
        self.assertEqual(r["totalInputTokens"], {"status": "DERIVED", "value": 2 + 649 + 2356})
        self.assertEqual(r["model"]["value"], "claude-sonnet-5-5")
        self.assertEqual(r["durationMs"]["value"], 1046)

    def test_costs_are_separated_and_unknown_where_unobservable(self):
        r = self.record
        self.assertEqual(r["hostReportedEstimate"]["value"], "0.0095429")
        self.assertEqual(r["hostReportedEstimate"]["basis"], "HOST_CLIENT_ESTIMATE")
        for key in ("billedCost", "subscriptionUsage", "listPriceEstimate"):
            self.assertEqual(r[key]["status"], "UNKNOWN", key)
        self.assertEqual(r["executionMode"], "subscription-cli")

    def test_adapter_classifies_the_real_result_as_success(self):
        tmp = tempfile.mkdtemp(prefix="ah03real-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        policy = c.ExecutionPolicy(allow_tools=(), host_limited_ok=True)
        request = c.HostRequest("t-1", "r-1", tmp, "reviewer", "x", 60, policy)
        result = FakeAdapter(Scenario(stdout=read("claude-result.sanitized.json")), "claude").run(request)
        self.assertEqual(result["executionStatus"], c.SUCCEEDED)
        self.assertEqual(result["structuredResult"]["text"], "PONG")
        self.assertEqual(result["sessionId"]["value"], "SANITIZED-SESSION_ID")
        self.assertEqual(result["model"]["value"], "claude-sonnet-5-5")


class RealCodexOutput(unittest.TestCase):
    def setUp(self):
        self.record = telemetry.normalize(read("codex-events.sanitized.jsonl"), "auto", execution_mode="subscription-cli")

    def test_tokens_and_cache_semantics(self):
        r = self.record
        self.assertEqual((r["provider"], r["host"], r["completeness"], r["usageScope"]), ("openai", "codex-cli", "COMPLETE", "single_turn"))
        self.assertEqual(r["cachedInputTokens"]["value"], 9600)
        self.assertEqual(r["inputTokens"], {"status": "DERIVED", "value": 16586 - 9600})  # cached <= input, consistent with the inference
        self.assertEqual(r["totalInputTokens"], {"status": "MEASURED", "value": 16586})
        self.assertEqual(r["cacheWriteTokens"], {"status": "MEASURED", "value": 0})  # cache_write_input_tokens: seen in real output only
        self.assertEqual(r["outputTokens"]["value"], 6)
        self.assertEqual(r["reasoningTokens"], {"status": "MEASURED", "value": 0})
        self.assertIn("CODEX_INPUT_INCLUDES_CACHED_IS_INFERRED", r["warnings"])  # still an inference after one run

    def test_unobservable_fields_stay_unknown(self):
        for key in ("model", "durationMs", "hostReportedEstimate", "billedCost", "subscriptionUsage", "listPriceEstimate"):
            self.assertEqual(self.record[key]["status"], "UNKNOWN", key)

    def test_adapter_classifies_the_real_events_as_success(self):
        tmp = tempfile.mkdtemp(prefix="ah03real-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        policy = c.ExecutionPolicy(allow_tools=(), host_limited_ok=True)
        request = c.HostRequest("t-1", "r-1", tmp, "reviewer", "x", 60, policy)
        result = FakeAdapter(Scenario(stdout=read("codex-events.sanitized.jsonl")), "codex").run(request)
        self.assertEqual(result["executionStatus"], c.SUCCEEDED)
        self.assertEqual(result["structuredResult"]["text"], "PONG")
        self.assertEqual(result["sessionId"]["value"], "SANITIZED-THREAD-ID")
        self.assertEqual(result["model"]["status"], "UNKNOWN")

    def test_cache_write_above_zero_is_flagged_not_silently_subtracted(self):
        events = [{"type": "thread.started", "thread_id": "t"}, {"type": "turn.started"},
                  {"type": "turn.completed", "usage": {"input_tokens": 100, "cached_input_tokens": 10, "cache_write_input_tokens": 40,
                                                       "output_tokens": 1, "reasoning_output_tokens": 0}}]
        r = telemetry.normalize(b.jsonl(events), "codex-jsonl")
        self.assertEqual(r["cacheWriteTokens"]["value"], 40)
        self.assertIn("CODEX_CACHE_WRITE_RELATION_TO_INPUT_UNKNOWN", r["warnings"])
        self.assertEqual(r["totalInputTokens"]["value"], 100)


class FixtureHygiene(unittest.TestCase):
    def test_no_identifiers_or_paths_in_real_fixtures(self):
        for name in os.listdir(REAL):
            text = read(name).decode("utf-8")
            for needle in (chr(92) + "Users" + chr(92), "/Users/", "/home/", "AppData", "@", "C:" + chr(92), "sk-", "Bearer"):
                self.assertNotIn(needle, text, "%s contains %r" % (name, needle))
            self.assertNotRegex(text, r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", name)


if __name__ == "__main__":
    unittest.main()
