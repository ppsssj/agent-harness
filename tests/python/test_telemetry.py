import copy
import json
import os
import shutil
import tempfile
import unittest
from datetime import date

import builders as b
from agent_harness import jsonutil, telemetry
from agent_harness.jsonutil import InputError

TABLE = telemetry.load_price_table(b.price_table())


def norm(events_or_bytes, fmt="auto", table=None, **kw):
    data = events_or_bytes if isinstance(events_or_bytes, bytes) else b.jsonl(events_or_bytes)
    return telemetry.normalize(data, fmt, price_table=table, **kw)


class ClaudeTests(unittest.TestCase):
    def test_normal_result(self):
        r = norm(b.dumps(b.claude_result()), table=TABLE, execution_mode="subscription-cli", run_id="run-1", agent_role="implementer")
        self.assertEqual((r["provider"], r["host"], r["completeness"], r["usageScope"]), ("anthropic", "claude-code", "COMPLETE", "whole_tree"))
        self.assertEqual(r["inputTokens"], {"status": "MEASURED", "value": 1200})
        self.assertEqual(r["cachedInputTokens"]["value"], 20000)
        self.assertEqual(r["cacheWriteTokens"]["value"], 3000)
        self.assertEqual(r["outputTokens"]["value"], 800)
        self.assertEqual(r["totalInputTokens"], {"status": "DERIVED", "value": 24200})
        self.assertEqual(r["durationMs"]["value"], 4200)
        self.assertEqual(r["model"]["value"], b.CLAUDE_MODEL)
        self.assertEqual(r["listPriceEstimate"]["value"], "0.0219")  # exact Decimal arithmetic from synthetic prices
        self.assertEqual(r["listPriceEstimate"]["basis"], "PRICE_TABLE")
        self.assertTrue(r["listPriceEstimate"]["priceTableSynthetic"])
        self.assertEqual(r["hostReportedEstimate"]["value"], "0.0123")
        self.assertEqual(r["hostReportedEstimate"]["basis"], "HOST_CLIENT_ESTIMATE")
        self.assertEqual(r["executionMode"], "subscription-cli")
        self.assertEqual(r["agentRole"]["value"], "implementer")

    def test_billed_and_subscription_never_inferred(self):
        r = norm(b.dumps(b.claude_result()), table=TABLE, execution_mode="subscription-cli")
        for key in ("billedCost", "subscriptionUsage"):
            self.assertEqual(r[key]["status"], "UNKNOWN")
            self.assertIsNone(r[key]["value"])
        self.assertNotEqual(r["listPriceEstimate"]["value"], r["hostReportedEstimate"]["value"])

    def test_true_zero_vs_unknown(self):
        usage = {"input_tokens": 10, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0, "output_tokens": 5}
        mu = {b.CLAUDE_MODEL: {"inputTokens": 10, "outputTokens": 5, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}
        r = norm(b.dumps(b.claude_result(usage=usage, model_usage=mu)))
        self.assertEqual(r["cachedInputTokens"], {"status": "MEASURED", "value": 0})
        mu_missing = {b.CLAUDE_MODEL: {"inputTokens": 10, "outputTokens": 5}}
        r2 = norm(b.dumps(b.claude_result(model_usage=mu_missing)))
        self.assertEqual(r2["cachedInputTokens"]["status"], "UNKNOWN")
        self.assertIsNone(r2["cachedInputTokens"]["value"])
        self.assertEqual(r2["totalInputTokens"]["status"], "UNKNOWN")

    def test_running_totals_not_double_counted(self):
        first = b.claude_result(total=0.01, uuid="a", model_usage={b.CLAUDE_MODEL: {"inputTokens": 100, "outputTokens": 10, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}})
        second = b.claude_result(total=0.03, uuid="b", model_usage={b.CLAUDE_MODEL: {"inputTokens": 300, "outputTokens": 30, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}})
        r = norm([first, second])
        self.assertEqual(r["inputTokens"]["value"], 300)  # not 400
        self.assertEqual(r["hostReportedEstimate"]["value"], "0.03")  # not 0.04
        self.assertEqual(r["durationMs"]["status"], "UNKNOWN")
        self.assertIn("MULTIPLE_RESULT_EVENTS_LAST_TOTAL_USED", r["warnings"])

    def test_repeated_event_with_uuid_counted_once(self):
        event = b.claude_result(uuid="same")
        r = norm([event, copy.deepcopy(event)])
        self.assertEqual(r["source"]["events"], 1)
        self.assertEqual(r["inputTokens"]["value"], 1200)
        self.assertTrue(any(w.startswith("DUPLICATE_EVENTS_IGNORED") for w in r["warnings"]))

    def test_no_model_usage_falls_back_to_main_loop_scope(self):
        r = norm(b.dumps(b.claude_result(model_usage=None)), table=TABLE)
        self.assertEqual(r["usageScope"], "main_loop_only")
        self.assertEqual(r["model"]["status"], "UNKNOWN")
        self.assertEqual(r["listPriceEstimate"], {"status": "UNKNOWN", "value": None, "reason": "MODEL_UNKNOWN"})
        self.assertIn("MODEL_USAGE_ABSENT_SUBAGENT_TOKENS_EXCLUDED", r["warnings"])
        self.assertEqual(r["inputTokens"]["value"], 1200)

    def test_multiple_models_summed_and_priced_each(self):
        mu = {"claude-synthetic-model": {"inputTokens": 1000, "outputTokens": 100, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0},
              "claude-other-model": {"inputTokens": 50, "outputTokens": 5, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}}
        r = norm(b.dumps(b.claude_result(model_usage=mu)), table=TABLE)
        self.assertEqual(r["inputTokens"]["value"], 1050)
        self.assertEqual(r["model"]["reason"], "MULTIPLE_MODELS")
        self.assertEqual(r["listPriceEstimate"]["reason"], "MODEL_NOT_IN_PRICE_TABLE")

    def test_no_price_table_means_no_estimate(self):
        r = norm(b.dumps(b.claude_result()))
        self.assertEqual(r["listPriceEstimate"]["reason"], "NO_PRICE_TABLE")
        self.assertEqual(r["hostReportedEstimate"]["status"], "MEASURED")

    def test_missing_result_event_is_incomplete(self):
        r = norm([{"type": "system", "subtype": "init"}], fmt="claude-json")
        self.assertEqual(r["completeness"], "INCOMPLETE")
        for key in ("inputTokens", "outputTokens", "cachedInputTokens", "durationMs", "hostReportedEstimate"):
            self.assertEqual(r[key]["status"], "UNKNOWN", key)
            self.assertIsNone(r[key]["value"])
        self.assertEqual(r["listPriceEstimate"]["status"], "UNKNOWN")

    def test_truncated_final_line(self):
        data = b.jsonl([{"type": "system", "subtype": "init"}]) + b'{"type":"result","total_cost'
        r = norm(data, fmt="claude-json")
        self.assertEqual(r["completeness"], "INCOMPLETE")
        self.assertIn("TRUNCATED_FINAL_LINE", r["warnings"])

    def test_malformed_middle_line_is_input_error(self):
        data = b'{"type":"system"}\n{oops\n{"type":"result"}\n'
        with self.assertRaises(InputError):
            telemetry.normalize(data, "claude-json")

    def test_invalid_numbers_rejected(self):
        for label, event in [("negative tokens", b.claude_result(usage={"input_tokens": -1, "output_tokens": 1}, model_usage=None)),
                             ("string tokens", b.claude_result(model_usage={b.CLAUDE_MODEL: {"inputTokens": "5", "outputTokens": 1}})),
                             ("negative cost", b.claude_result(total=-1)),
                             ("float tokens", b.claude_result(model_usage={b.CLAUDE_MODEL: {"inputTokens": 1.5, "outputTokens": 1}}))]:
            with self.subTest(label):
                with self.assertRaises(InputError):
                    norm(b.dumps(event))
        for text in (b'{"type":"result","total_cost_usd":NaN}', b'{"type":"result","total_cost_usd":Infinity}'):
            with self.assertRaises(InputError):
                telemetry.normalize(text, "claude-json")

    def test_float_cost_has_no_binary_error(self):
        r = norm(b.dumps(b.claude_result(total=0.1)))
        self.assertEqual(r["hostReportedEstimate"]["value"], "0.1")


class CodexTests(unittest.TestCase):
    def test_normal_turn_no_double_count(self):
        r = norm(b.codex_events())
        self.assertEqual((r["provider"], r["host"], r["completeness"], r["usageScope"]), ("openai", "codex-cli", "COMPLETE", "single_turn"))
        self.assertEqual(r["cachedInputTokens"]["value"], 24448)
        self.assertEqual(r["inputTokens"], {"status": "DERIVED", "value": 315})  # 24763 - 24448
        self.assertEqual(r["totalInputTokens"], {"status": "MEASURED", "value": 24763})  # source input_tokens; cache not re-added
        self.assertEqual(r["outputTokens"]["value"], 122)
        self.assertEqual(r["reasoningTokens"], {"status": "MEASURED", "value": 0})
        self.assertIn("CODEX_INPUT_INCLUDES_CACHED_IS_INFERRED", r["warnings"])

    def test_unreported_fields_are_unknown(self):
        r = norm(b.codex_events())
        for key in ("cacheWriteTokens", "durationMs", "requestCount", "retryCount", "billedCost", "subscriptionUsage", "hostReportedEstimate", "model"):
            self.assertEqual(r[key]["status"], "UNKNOWN", key)
        self.assertEqual(r["listPriceEstimate"]["status"], "UNKNOWN")

    def test_incremental_vs_cumulative_assumption(self):
        events = b.codex_events(input_tokens=100, cached=40, output=10, turns=2)
        inc = norm(events)
        self.assertEqual(inc["outputTokens"]["value"], 20)
        self.assertEqual(inc["accumulation"], "SUMMED_INCREMENTAL_ASSUMED")
        cum = norm(events, codex_usage="cumulative")
        self.assertEqual(cum["outputTokens"]["value"], 10)
        self.assertEqual(cum["accumulation"], "LAST_EVENT_CUMULATIVE_ASSUMED")

    def test_cumulative_decrease_is_unknown(self):
        events = b.codex_events(turns=2)
        events[-1]["usage"]["output_tokens"] = 1
        r = norm(events, codex_usage="cumulative")
        self.assertEqual(r["outputTokens"]["status"], "UNKNOWN")

    def test_cached_exceeds_input_contradiction(self):
        r = norm(b.codex_events(input_tokens=10, cached=50))
        self.assertEqual(r["inputTokens"]["reason"], "SEMANTICS_CONTRADICTED")
        self.assertEqual(r["cachedInputTokens"]["status"], "UNKNOWN")

    def test_incomplete_logs(self):
        cases = {"no events": b"", "only start": b.codex_events()[:2], "no completion": b.codex_events()[:3]}
        for label, events in cases.items():
            with self.subTest(label):
                r = norm(events, fmt="codex-jsonl")
                self.assertEqual(r["completeness"], "INCOMPLETE")
                self.assertEqual(r["inputTokens"]["status"], "UNKNOWN")
                self.assertIsNone(r["outputTokens"]["value"])

    def test_second_turn_started_but_not_completed(self):
        events = b.codex_events() + [{"type": "turn.started"}]
        r = norm(events)
        self.assertEqual(r["completeness"], "INCOMPLETE")
        self.assertIn("STARTED_TURN_WITHOUT_COMPLETION", r["warnings"])

    def test_turn_failed(self):
        r = norm([{"type": "thread.started", "thread_id": "t"}, {"type": "turn.started"}, {"type": "turn.failed", "error": {"message": "x"}}])
        self.assertEqual(r["completeness"], "INCOMPLETE")
        self.assertEqual(r["inputTokens"]["status"], "UNKNOWN")

    def test_missing_usage_keys(self):
        events = b.codex_events()
        del events[-1]["usage"]["cached_input_tokens"]
        r = norm(events)
        self.assertEqual(r["cachedInputTokens"]["status"], "UNKNOWN")
        self.assertEqual(r["inputTokens"]["status"], "UNKNOWN")  # cannot split without cached

    def test_reasoning_requires_declared_billing_for_estimate(self):
        model_table = telemetry.load_price_table(b.price_table())
        events = b.codex_events(reasoning=50)
        r = norm(events, table=model_table)
        self.assertEqual(r["listPriceEstimate"]["status"], "UNKNOWN")


class PricingTests(unittest.TestCase):
    def test_price_table_validation(self):
        bad = [b.price_table(source=""), b.price_table(unit="per_token"), b.price_table(synthetic="yes"), b.price_table(effectiveFrom="2026/01/01"),
               b.price_table(models={}), b.price_table(extra=1)]
        bad.append(b.price_table(models={"m": {"input": "x", "output": "1"}}))
        bad.append(b.price_table(models={"m": {"input": "1"}}))
        bad.append(b.price_table(models={"m": {"input": "-1", "output": "1"}}))
        bad.append(b.price_table(models={"m": {"input": 1, "output": "1"}}))
        for table in bad:
            with self.subTest(table):
                with self.assertRaises(InputError):
                    telemetry.load_price_table(table)

    def test_effective_date(self):
        data = b.dumps(b.claude_result())
        late = telemetry.load_price_table(b.price_table(effectiveFrom="2027-01-01"))
        r = telemetry.normalize(data, "auto", price_table=late, observed_at=date(2026, 12, 29))
        self.assertEqual(r["listPriceEstimate"]["reason"], "PRICE_TABLE_NOT_EFFECTIVE")
        r = telemetry.normalize(data, "auto", price_table=TABLE, observed_at=date(2026, 12, 29))
        self.assertEqual(r["listPriceEstimate"]["status"], "DERIVED")
        r = telemetry.normalize(data, "auto", price_table=TABLE)
        self.assertIn("OBSERVED_AT_NOT_SUPPLIED_PRICE_DATE_NOT_CHECKED", r["warnings"])

    def test_priced_class_with_unknown_count_is_unknown(self):
        mu = {b.CLAUDE_MODEL: {"inputTokens": 10, "outputTokens": 5, "cacheReadInputTokens": 7}}
        r = norm(b.dumps(b.claude_result(model_usage=mu)), table=TABLE)
        self.assertEqual(r["listPriceEstimate"]["status"], "UNKNOWN")

    def test_class_without_price_entry_blocks_unless_zero_or_null(self):
        entry = {"input": "2", "output": "10", "reasoningBilledAs": "included_in_output"}
        table = telemetry.load_price_table(b.price_table(models={b.CLAUDE_MODEL: entry}))
        r = norm(b.dumps(b.claude_result()), table=table)
        self.assertTrue(r["listPriceEstimate"]["reason"].startswith("NO_PRICE_FOR_TOKEN_CLASS"))
        entry.update(cacheRead=None, cacheWrite=None)
        table = telemetry.load_price_table(b.price_table(models={b.CLAUDE_MODEL: entry}))
        r = norm(b.dumps(b.claude_result()), table=table)
        self.assertEqual(r["listPriceEstimate"]["value"], "0.0104")  # 1200*2/1e6 + 800*10/1e6; cache explicitly not billed here

    def test_no_builtin_prices(self):
        r = norm(b.dumps(b.claude_result()))
        self.assertEqual(r["listPriceEstimate"]["status"], "UNKNOWN")


class SummaryTests(unittest.TestCase):
    def rec(self, events_or_bytes, **kw):
        return norm(events_or_bytes, **kw)

    def test_groups_never_mix_and_costs_stay_separate(self):
        a = self.rec(b.dumps(b.claude_result()), table=TABLE, execution_mode="subscription-cli")
        c = self.rec(b.dumps(b.claude_result(total=0.05, model_usage={b.CLAUDE_MODEL: {"inputTokens": 5, "outputTokens": 5, "cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}})), table=TABLE, execution_mode="api-key-cli")
        x = self.rec(b.codex_events(), execution_mode="subscription-cli")
        s = telemetry.summarize([a, c, x])
        self.assertEqual(len(s["groups"]), 3)
        modes = {(g["provider"], g["executionMode"]) for g in s["groups"]}
        self.assertEqual(modes, {("anthropic", "subscription-cli"), ("anthropic", "api-key-cli"), ("openai", "subscription-cli")})
        sub = next(g for g in s["groups"] if (g["provider"], g["executionMode"]) == ("anthropic", "subscription-cli"))
        self.assertEqual(sub["costs"]["listPriceEstimate"]["buckets"][0]["value"], "0.0219")
        self.assertEqual(sub["costs"]["hostReportedEstimate"]["buckets"][0]["value"], "0.0123")
        self.assertEqual(sub["costs"]["billedCost"]["buckets"], [])
        self.assertEqual(sub["costs"]["billedCost"]["unknownRecords"], 1)
        self.assertEqual(sub["costs"]["subscriptionUsage"]["knownRecords"], 0)

    def test_partial_totals_and_unknown_cost_counts(self):
        a = self.rec(b.dumps(b.claude_result()), table=TABLE)
        incomplete = self.rec(b"", fmt="claude-json")
        s = telemetry.summarize([a, incomplete])
        g = s["groups"][0]
        self.assertEqual(g["totals"]["inputTokens"], {"status": "PARTIAL", "value": 1200, "knownRecords": 1, "totalRecords": 2})
        self.assertEqual(g["incompleteRecords"], 1)
        self.assertEqual(g["costs"]["listPriceEstimate"]["unknownRecords"], 1)

    def test_all_unknown_total_is_unknown_not_zero(self):
        s = telemetry.summarize([self.rec(b"", fmt="codex-jsonl")])
        total = s["groups"][0]["totals"]["inputTokens"]
        self.assertEqual((total["status"], total["value"]), ("UNKNOWN", None))

    def test_price_versions_and_currencies_not_summed(self):
        a = self.rec(b.dumps(b.claude_result()), table=TABLE)
        t2 = telemetry.load_price_table(b.price_table(version="2027-01-01", currency="EUR"))
        c = self.rec(b.dumps(b.claude_result(total=0.5)), table=t2)
        s = telemetry.summarize([a, c])
        buckets = s["groups"][0]["costs"]["listPriceEstimate"]["buckets"]
        self.assertEqual(len(buckets), 2)
        self.assertEqual({(x["currency"], x["priceTableVersion"]) for x in buckets}, {("USD", "2026-12-29"), ("EUR", "2027-01-01")})

    def test_same_source_twice_rejected(self):
        a = self.rec(b.dumps(b.claude_result()))
        with self.assertRaises(InputError):
            telemetry.summarize([a, copy.deepcopy(a)])

    def test_tampered_records_rejected(self):
        a = self.rec(b.dumps(b.claude_result()))
        for label, mutate in {"unknown with value": lambda r: r["billedCost"].update(value="0"),
                              "measured without value": lambda r: r["inputTokens"].update(value=None),
                              "negative tokens": lambda r: r["inputTokens"].update(value=-5),
                              "bad status": lambda r: r["inputTokens"].update(status="MAYBE"),
                              "cost no currency": lambda r: r["hostReportedEstimate"].pop("currency")}.items():
            with self.subTest(label):
                bad = copy.deepcopy(a)
                mutate(bad)
                with self.assertRaises(InputError):
                    telemetry.summarize([bad])

    def test_record_json_roundtrip_has_no_floats(self):
        text = json.dumps(self.rec(b.dumps(b.claude_result()), table=TABLE))
        self.assertNotIn("0.021900000", text)
        again = json.loads(text, parse_float=lambda t: (_ for _ in ()).throw(AssertionError("float in record: " + t)))
        self.assertEqual(again["listPriceEstimate"]["value"], "0.0219")


class DetectionTests(unittest.TestCase):
    def test_auto_detect(self):
        self.assertEqual(norm(b.dumps(b.claude_result()))["host"], "claude-code")
        self.assertEqual(norm(b.codex_events())["host"], "codex-cli")
        with self.assertRaises(InputError):
            norm([{"type": "mystery"}])
        with self.assertRaises(InputError):
            norm(b"")

    def test_invalid_options(self):
        data = b.dumps(b.claude_result())
        for kw in ({"execution_mode": "free"}, {"run_id": "bad id!"}, {"codex_usage": "both"}):
            with self.assertRaises(InputError):
                telemetry.normalize(data, "auto", **kw)


if __name__ == "__main__":
    unittest.main()
