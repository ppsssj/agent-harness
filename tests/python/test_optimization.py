"""AH-18: token budget control and context pack optimization. Offline; no AI call. The AH-15 numbers are replayed from the recorded analysis."""
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))

from agent_harness import contextpack  # noqa: E402
from agent_harness.hosts import stream_usage  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import budget as bud  # noqa: E402

# AH-15 stopped call: input-side size of each completed response (docs/AH_15_TOKEN_ANALYSIS.md)
AH15 = [23786, 28932, 34457, 38061, 39422, 40230, 43169, 47228]


def stream(sizes):
    events = []
    for i, size in enumerate(sizes):
        events.append({"type": "assistant", "message": {"id": "m%d" % i, "usage": {"input_tokens": 1, "cache_read_input_tokens": size - 1, "cache_creation_input_tokens": 0}}})
    return ("\n".join(json.dumps(e) for e in events) + "\n").encode()


def call(step, total, status="MEASURED", partial=None):
    field = lambda v: {"status": status, "value": v}
    out = {"step": step, "telemetry": {"totalInputTokens": field(total), "outputTokens": field(0)}}
    if partial is not None:
        out["partialUsage"] = {"observedInputSideTokens": partial}
    return out


def unknown_call(step, partial=None):
    out = {"step": step, "telemetry": {"totalInputTokens": {"status": "UNKNOWN", "value": None}, "outputTokens": {"status": "UNKNOWN", "value": None}}}
    if partial is not None:
        out["partialUsage"] = {"observedInputSideTokens": partial}
    return out


class PredictiveMonitorTests(unittest.TestCase):
    def test_completed_mode_reproduces_the_ah15_overshoot(self):
        cap = 250000
        stop_at = next(n for n in range(1, 9) if stream_usage.make_input_cap_monitor(cap)(stream(AH15[:n])))
        self.assertEqual(stop_at, 8)
        self.assertEqual(sum(AH15), 295285)  # 45,285 over the cap

    def test_predicted_mode_stops_one_response_earlier_and_stays_under_the_cap(self):
        cap = 250000
        monitor = stream_usage.make_predictive_cap_monitor(cap)
        stop_at = next(n for n in range(1, 9) if monitor(stream(AH15[:n])))
        self.assertEqual(stop_at, 7)
        self.assertLessEqual(sum(AH15[:stop_at]), cap)  # 248,057: no overshoot in this replay
        self.assertTrue(monitor(stream(AH15[:7])).startswith("STREAM_PREDICTED_TOKEN_CAP:248057"))

    def test_predicted_mode_boundaries(self):
        monitor = stream_usage.make_predictive_cap_monitor(100)
        self.assertIsNone(monitor(b""))                         # nothing completed yet
        self.assertIsNone(monitor(stream([50])))                # 50 + 50 == cap: the next response still fits exactly
        self.assertIsNotNone(monitor(stream([51])))             # 51 + 51 > cap
        self.assertIsNone(stream_usage.make_predictive_cap_monitor(102)(stream([51])))      # 51 + 51 == 102: still fits
        self.assertIsNotNone(stream_usage.make_predictive_cap_monitor(101)(stream([51])))   # 102 > 101
        self.assertIsNotNone(monitor(stream([30, 40])))         # 70 + 40 = 110 > 100: the next response cannot fit

    def test_a_partial_last_line_is_ignored(self):
        data = stream([60])
        self.assertIsNone(stream_usage.make_predictive_cap_monitor(1000)(data[:-5]))

    def test_the_policy_validates_the_mode(self):
        from agent_harness.hosts import contract as hc
        with self.assertRaises(InputError):
            hc.validate_request(hc.HostRequest("t-1", "r-1", tempfile.gettempdir(), "reviewer", "go", 60, hc.ExecutionPolicy(stream_stop_mode="eager")))


class RealStreamReplayTests(unittest.TestCase):
    """A recorded real Claude stream (tests/python/fixtures). This replays the guard on real events; it is not a new model run."""
    SAMPLE = os.path.join(HERE, "fixtures", "real-stream-sample.jsonl")

    def data(self):
        with open(self.SAMPLE, "rb") as f:
            return f.read()

    def test_sizes_sum_to_the_observed_total(self):
        sizes = stream_usage.response_sizes(self.data())
        self.assertEqual(sum(sizes), stream_usage.input_side_tokens(self.data())[0])
        self.assertTrue(sizes)

    def test_predicted_never_stops_later_than_completed_and_never_before_a_response(self):
        data, sizes = self.data(), stream_usage.response_sizes(self.data())
        lines = data.split(b"\n")
        for cap in (1000, sizes[0], sum(sizes) // 2, sum(sizes) - 1, sum(sizes), sum(sizes) * 2):
            first_pred = first_done = None
            for n in range(1, len(lines) + 1):
                chunk = b"\n".join(lines[:n]) + b"\n"
                if first_pred is None and stream_usage.make_predictive_cap_monitor(cap)(chunk):
                    first_pred = len(stream_usage.response_sizes(chunk))
                if first_done is None and stream_usage.make_input_cap_monitor(cap)(chunk):
                    first_done = len(stream_usage.response_sizes(chunk))
            if first_done is not None:
                self.assertIsNotNone(first_pred, cap)
                self.assertLessEqual(first_pred, first_done)
            if first_pred is not None:
                self.assertGreaterEqual(first_pred, 1)

    def test_a_call_that_fits_its_cap_is_never_stopped_early_by_the_completed_monitor(self):
        total = sum(stream_usage.response_sizes(self.data()))
        self.assertIsNone(stream_usage.make_input_cap_monitor(total + 1)(self.data()))

    def test_the_predicted_monitor_can_stop_a_call_that_would_have_fitted(self):
        # documented trade-off: a cap just above the total can still trigger the prediction at the last response
        sizes = stream_usage.response_sizes(self.data())
        if len(sizes) > 1:
            self.assertIsNotNone(stream_usage.make_predictive_cap_monitor(sum(sizes) + sizes[-1] - 1)(self.data()))


class BudgetControlTests(unittest.TestCase):
    def test_per_call_cap_is_independent_of_the_total(self):
        b = bud.parse_budget({"maxTokens": 400000, "enforceStreamInput": True, "v2": True, "perCallMaxTokens": 120000})
        self.assertEqual(bud.call_input_cap(b, [], "implement"), 120000)
        self.assertEqual(bud.call_input_cap(b, [call("implement", 350000)], "review"), 50000)  # the total is the smaller one now

    def test_reserve_is_kept_for_the_review(self):
        b = bud.parse_budget({"maxTokens": 200000, "enforceStreamInput": True, "reserveTokens": 60000})
        self.assertEqual(bud.call_input_cap(b, [], "implement"), 140000)
        self.assertEqual(bud.call_input_cap(b, [], "review"), 200000)  # the review itself may use the reserve

    def test_step_cap_minus_what_the_step_used(self):
        b = bud.parse_budget({"enforceStreamInput": True, "v2": True, "stepMaxTokens": {"implement": 100000}})
        self.assertEqual(bud.call_input_cap(b, [call("implement", 30000)], "implement"), 70000)

    def test_cap_has_a_floor(self):
        b = bud.parse_budget({"maxTokens": 200000, "enforceStreamInput": True, "reserveTokens": 199999})
        self.assertEqual(bud.call_input_cap(b, [], "implement"), 1000)

    def test_unknown_usage_blocks_the_cap_by_default_and_is_a_lower_bound_otherwise(self):
        b = bud.parse_budget({"maxTokens": 300000, "enforceStreamInput": True})
        self.assertIsNone(bud.call_input_cap(b, [unknown_call("implement", 295285)], "implement"))
        allow = bud.parse_budget({"maxTokens": 300000, "enforceStreamInput": True, "onUnknownUsage": "allow", "v2": True})
        self.assertEqual(bud.call_input_cap(allow, [unknown_call("implement", 295285)], "implement"), 4715)

    def test_observed_lower_bound_exhausts_the_budget_even_though_usage_is_unknown(self):
        b = bud.parse_budget({"maxTokens": 250000, "onUnknownUsage": "allow", "v2": True})
        reasons, _ = bud.check_before_call(b, 1, 1000, [unknown_call("implement", 295285)], 60, step="review")
        self.assertIn("TOKEN_BUDGET_EXHAUSTED_BY_OBSERVED_LOWER_BOUND", reasons)
        below = bud.check_before_call(b, 1, 1000, [unknown_call("implement", 100000)], 60, step="review")[0]
        self.assertNotIn("TOKEN_BUDGET_EXHAUSTED_BY_OBSERVED_LOWER_BOUND", below)  # UNKNOWN is not zero, but a low bound is not a stop either
        self.assertEqual(bud.usage_from_calls([unknown_call("implement", 295285)], b)["tokensKnown"], 0)  # the bound is never added to the known total

    def test_context_estimate_for_the_ah15_prompt(self):
        b = bud.parse_budget({"maxTokens": 200000, "enforceStreamInput": True})
        e = bud.estimate_call(b, 41000, [], "implement")
        self.assertTrue(e["estimated"])
        self.assertTrue(20000 < e["contextTokensFirstResponse"] < 26000)  # observed 23,786
        self.assertEqual(e["maxOvershootTokens"], e["contextTokensFirstResponse"])
        self.assertEqual(bud.estimate_call(bud.parse_budget({"maxTokens": 200000, "enforceStreamInput": True, "streamStopMode": "predicted"}), 41000, [], "implement")["maxOvershootTokens"], None)

    def test_warnings_for_a_huge_context_and_the_share_refusal(self):
        b = bud.parse_budget({"maxTokens": 100000, "enforceStreamInput": True, "maxContextShare": 0.2})
        e = bud.estimate_call(b, 41000, [], "implement")
        self.assertIn("CONTEXT_EXCEEDS_SHARE", e["warnings"])
        self.assertIn("FEWER_THAN_6_RESPONSES_FIT", e["warnings"])
        reasons, _ = bud.check_before_call(b, 0, 0, [], 60, step="implement", prompt_bytes=41000)
        self.assertIn("CONTEXT_TOO_LARGE_FOR_BUDGET", reasons)
        ok, _ = bud.check_before_call(b, 0, 0, [], 60, step="implement", prompt_bytes=4000)
        self.assertNotIn("CONTEXT_TOO_LARGE_FOR_BUDGET", ok)
        self.assertEqual(bud.estimate_call(bud.parse_budget({"maxTokens": 10000, "enforceStreamInput": True}), 41000, [], "implement")["warnings"][0], "FIRST_RESPONSE_EXCEEDS_CAP")

    def test_defaults_keep_the_baseline_behaviour(self):
        b = bud.parse_budget({"maxTokens": 150000, "enforceStreamInput": True})
        self.assertEqual((b.per_call_max_tokens, b.reserve_tokens, b.stream_stop_mode, b.max_context_share), (None, 0, "completed", None))
        self.assertEqual(bud.call_input_cap(b, [call("implement", 30000)], "implement"), 120000)

    def test_invalid_values_are_refused(self):
        for bad in ({"streamStopMode": "x"}, {"maxContextShare": 0}, {"maxContextShare": 1.5}, {"perCallMaxTokens": 10}, {"reserveTokens": -1}):
            with self.assertRaises(InputError, msg=str(bad)):
                bud.parse_budget(bad)

    def test_without_v2_the_baseline_cap_is_unchanged_even_with_step_caps_and_unknown_usage(self):
        old = bud.parse_budget({"maxTokens": 300000, "enforceStreamInput": True, "stepMaxTokens": {"implement": 50000}, "onUnknownUsage": "allow"})
        self.assertEqual(bud.call_input_cap(old, [call("implement", 30000)], "implement"), 270000)   # the step cap is NOT a stream cap here
        self.assertIsNone(bud.call_input_cap(old, [unknown_call("implement", 295285)], "implement"))  # unknown stays None
        self.assertIsNone(bud.call_input_cap(bud.parse_budget({"enforceStreamInput": True, "stepMaxTokens": {"implement": 50000}}), []))
        reasons, _ = bud.check_before_call(bud.parse_budget({"maxTokens": 250000, "onUnknownUsage": "allow"}), 1, 1, [unknown_call("implement", 295285)], 60, step="review")
        self.assertNotIn("TOKEN_BUDGET_EXHAUSTED_BY_OBSERVED_LOWER_BOUND", reasons)

    def test_new_failures_are_not_retried(self):
        for code in ("STREAM_PREDICTED_TOKEN_CAP", "CONTEXT_TOO_LARGE_FOR_BUDGET"):
            self.assertFalse(bud.host_failure_retriable({"executionStatus": "FAILED", "failureReasons": [code]}))


class ContextOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ah18-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        with open(os.path.join(self.root, "a.ts"), "w", encoding="utf-8", newline="\n") as f:
            f.write("import x from 'y';\n\nexport function alpha(a: number) {\n  if (a) {\n    return { a };\n  }\n  return 0;\n}\n\nexport const beta = () => {\n  return 1;\n};\n\nconst gamma = 3;\n")
        with open(os.path.join(self.root, "m.py"), "w", encoding="utf-8", newline="\n") as f:
            f.write("import os\n\n\ndef one():\n    return 1\n\n\nclass Two:\n    def m(self):\n        return 2\n\n\nx = 1\n")

    def read(self, name):
        with open(os.path.join(self.root, name), encoding="utf-8") as f:
            return f.read()

    def test_symbol_resolution_brace_and_indent(self):
        self.assertEqual(contextpack.find_symbol(self.read("a.ts"), "alpha"), (3, 8))
        self.assertEqual(contextpack.find_symbol(self.read("a.ts"), "beta"), (10, 12))
        self.assertEqual(contextpack.find_symbol(self.read("a.ts"), "gamma"), (14, 14))
        self.assertEqual(contextpack.find_symbol(self.read("m.py"), "Two"), (8, 10))
        self.assertIsNone(contextpack.find_symbol("const a = 1;", "missing"))

    def test_optimize_resolves_symbols_merges_and_drops(self):
        files, notes = contextpack.optimize_files(self.root, ["a.ts#sym=alpha", "a.ts#L5-L10", "a.ts#L12-L12", "a.ts#L3-L8", "m.py", "m.py#L1-L3", "m.py#L1-L3"])
        self.assertEqual(files, ["a.ts#L3-L10", "a.ts#L12-L12", "m.py"])  # line 11 is a real gap and stays out
        self.assertTrue(any(n.get("dropped") == "INSIDE_WHOLE_FILE_ENTRY" for n in notes))

    def test_adjacent_ranges_merge_but_a_gap_does_not(self):
        self.assertEqual(contextpack.optimize_files(self.root, ["a.ts#L3-L5", "a.ts#L6-L8"])[0], ["a.ts#L3-L8"])
        self.assertEqual(contextpack.optimize_files(self.root, ["a.ts#L3-L5", "a.ts#L7-L8"])[0], ["a.ts#L3-L5", "a.ts#L7-L8"])

    def test_a_missing_symbol_falls_back_to_the_whole_file_never_to_nothing(self):
        files, notes = contextpack.optimize_files(self.root, ["a.ts#sym=nope"])
        self.assertEqual(files, ["a.ts"])
        self.assertEqual(notes[0]["fallback"], "SYMBOL_NOT_FOUND_WHOLE_FILE")

    def test_the_optimized_pack_shows_every_requested_line_once_and_is_smaller(self):
        naive, nm = contextpack.build_pack(self.root, ["a.ts#L3-L8", "a.ts#L5-L12", "a.ts"])
        shaped_files, _ = contextpack.optimize_files(self.root, ["a.ts#L3-L8", "a.ts#L5-L12", "a.ts"])
        shaped, sm = contextpack.build_pack(self.root, shaped_files)
        self.assertLess(sm["bytes"], nm["bytes"])
        self.assertEqual(shaped.count("export function alpha"), 1)
        self.assertEqual(naive.count("export function alpha"), 2)  # the duplication this removes
        overlap, _ = contextpack.optimize_files(self.root, ["a.ts#L3-L8", "a.ts#L5-L12"])
        text, _ = contextpack.build_pack(self.root, overlap)
        for needle in ("export function alpha", "export const beta", "return 1;"):
            self.assertIn(needle, text)  # nothing that was asked for is missing

    def test_optimization_never_loses_a_requested_line(self):
        import random
        rnd = random.Random(18)
        total = len(self.read("a.ts").split("\n"))
        for _ in range(200):
            reqs = []
            for _ in range(rnd.randint(1, 5)):
                a = rnd.randint(1, total)
                reqs.append((a, rnd.randint(a, total)))
            want = {n for a, b in reqs for n in range(a, b + 1)}
            files, _ = contextpack.optimize_files(self.root, ["a.ts#L%d-L%d" % r for r in reqs])
            got = set()
            for spec in files:
                _, a, b = contextpack.split_range(spec)
                got |= set(range(a, b + 1))
            self.assertEqual(got, want, reqs)  # the same lines, no more and no fewer

    def test_symbol_fallback_is_visible_with_its_cost(self):
        _, notes = contextpack.optimize_files(self.root, ["a.ts#sym=nope"])
        self.assertGreater(notes[0]["wholeFileBytes"], 100)

    def test_unsafe_paths_still_refused_after_shaping(self):
        files, _ = contextpack.optimize_files(self.root, ["../x.ts#sym=a", ".env#L1-L2"])
        _, manifest = contextpack.build_pack(self.root, files)
        self.assertEqual([e["included"] for e in manifest["files"]], [False, False])

    def test_manifest_records_an_estimated_size(self):
        _, manifest = contextpack.build_pack(self.root, ["a.ts"])
        self.assertEqual(manifest["estimatedTokens"], contextpack.estimate_tokens(len(_.encode())))

    def test_cli_context_plan_and_resume(self):
        ah = os.path.join(HERE, "..", "..", "tools", "ah.py")
        out = subprocess.run([sys.executable, ah, "context", "plan", "--project", self.root, "--files", "a.ts#sym=alpha", "a.ts#L5-L9", "--optimize"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        plan = json.loads(out.stdout)
        self.assertEqual(plan["files"], ["a.ts#L3-L9"])
        self.assertTrue(plan["estimate"])
        out = subprocess.run([sys.executable, ah, "context", "resume", "--project", self.root, "--changed", "a.ts", "--remaining", "x"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("ALREADY DONE", out.stdout)

    def test_resume_pack_lists_done_files_without_their_text(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "-c", "user.email=t@t", "-c", "user.name=t", "add", "."], check=True)
        subprocess.run(["git", "-C", self.root, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base"], check=True)
        with open(os.path.join(self.root, "a.ts"), "a", encoding="utf-8") as f:
            f.write("export const delta = 4;\n")
        with open(os.path.join(self.root, "new.ts"), "w", encoding="utf-8") as f:
            f.write("export const n = 1;\n")
        text, manifest = contextpack.resume_pack(self.root, ["a.ts", "new.ts", ".env", "gone.ts"], remaining="wire scene.ts")
        self.assertIn("ALREADY DONE", text)
        self.assertIn("REMAINING WORK: wire scene.ts", text)
        self.assertNotIn("export const delta", text)  # no file text: the model reads on demand
        self.assertEqual({r["path"]: r["delta"] for r in manifest["files"]}, {"a.ts": "+1 -0", "new.ts": "new file"})
        self.assertEqual(sorted(manifest["skipped"]), [".env", "gone.ts"])
        self.assertLess(manifest["estimatedTokens"], 400)


if __name__ == "__main__":
    unittest.main()


class SpecTemplateTests(unittest.TestCase):
    """The two conditions' specs load on the right harness and differ only by the AH-18 fields."""
    def test_b_and_c_specs_differ_only_in_the_controls(self):
        import importlib.util
        from agent_harness.workflow import spec as specmod
        mod_spec = importlib.util.spec_from_file_location("ah18_make_spec", os.path.join(HERE, "..", "..", "examples", "ah18", "make_spec.py"))
        mod = importlib.util.module_from_spec(mod_spec)
        mod_spec.loader.exec_module(mod)
        root = tempfile.mkdtemp(prefix="ah18-spec-")
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        prompt = os.path.join(root, "prompt.txt")
        with open(prompt, "w", encoding="utf-8") as f:
            f.write("do the task")
        for product in ("cogic", "peephole"):
            built = {}
            for cond in ("B", "C"):
                args = ["--condition", cond, "--product", product, "--project", root, "--sha", "a" * 40, "--task-id", "t-1", "--run-id", "r-1", "--prompt-file", prompt,
                        "--scope", "src/x.ts", "--context", "src/x.ts#sym=foo",
                        "--checks-profile", os.path.join(tempfile.gettempdir(), "ah18-trusted", "profile.json"), "--checks-digest", "b" * 64,
                        "--checks-output", os.path.join(tempfile.gettempdir(), "ah18-trusted", "evidence")]
                out = os.path.join(root, cond + product + ".json")
                self.assertEqual(mod.main(args + ["--out", out]), 0)
                with open(out, encoding="utf-8") as f:
                    built[cond] = json.load(f)
                specmod.load_spec(built[cond])
            b, c = built["B"], built["C"]
            self.assertEqual({k: v for k, v in c["budget"].items() if k in b["budget"]}, b["budget"])  # every shared limit identical
            extra = set(c["budget"]) - set(b["budget"])
            self.assertEqual(extra, {"v2", "streamStopMode", "reserveTokens", "perCallMaxTokens", "maxContextShare"})
            self.assertEqual({k: v for k, v in c.items() if k not in ("budget", "context")}, {k: v for k, v in b.items() if k not in ("budget", "context")})
            self.assertTrue(c["context"]["optimize"] and "optimize" not in b["context"])
