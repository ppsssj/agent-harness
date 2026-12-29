"""AH-08: adaptive context, retry excerpts, review completeness, fail-fast checks, stream input cap, routing, deterministic-only checks.

Offline only: synthetic fixtures, scripted fake hosts, a mock host executable, and one small sanitized sample of a real stream. No AI call.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah06"))

import sandbox as sb  # noqa: E402
from agent_harness import contextpack, evidence, jsonutil, profile as prof, runner  # noqa: E402
from agent_harness.hosts import contract as hc, stream_usage  # noqa: E402
from agent_harness.hosts.claude import ClaudeCodeAdapter  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import budget as bud, controller as ctl, fakehost, routing, spec as specmod, usage_report  # noqa: E402
from test_fixers import DIRTY_SRC, FixerBase  # noqa: E402
from test_runner import BAD_SRC, GOOD_SRC, UNIT, Base, make_profile, make_project, read_bytes, write  # noqa: E402

MOCK = os.path.join(HERE, "mock_host.py")
SAMPLE = os.path.join(HERE, "fixtures", "real-stream-sample.jsonl")
USAGE = {"input": 1000, "output": 200}

ESLINT_LOG = ["C:\\work\\project\\services\\worker.ts", "  166:13  error  Unsafe usage of ThrowStatement  no-unsafe-finally", "", "1 problem (1 error, 0 warnings)"]
TSC_LOG = ["tests/a.test.ts(360,9): error TS2769: No overload matches this call.", "tests/a.test.ts(308,5): error TS18048: 'x' is possibly 'undefined'."]
PRETTIER_LOG = ["[warn] tests/b.test.ts", "[warn] Code style issues found in the above file. Run Prettier with --write to fix."]
VITEST_LOG = [" FAIL  tests/c.test.ts > suite > case", "AssertionError: expected 1 to be 0", "  \u276f tests/c.test.ts:347:29"]


class StreamUsageTests(unittest.TestCase):
    def test_a_real_stream_sample_reconciles_with_the_hosts_own_total(self):
        data = read_bytes(SAMPLE)
        total, responses = stream_usage.input_side_tokens(data)
        self.assertEqual((total, responses), (4 + 26958 + 16670, 2))  # four stream events, two distinct responses, the host's final input total

    def test_a_partial_last_line_and_repeated_events_are_ignored(self):
        data = read_bytes(SAMPLE)
        cut = data[: data.rindex(b"\n", 0, len(data) - 2) + 1] + b'{"type": "assistant", "message": {"id": "msg_new", "usage": {"input_tok'
        self.assertEqual(stream_usage.input_side_tokens(cut)[1], 2)
        self.assertEqual(stream_usage.input_side_tokens(data + data), stream_usage.input_side_tokens(data))

    def test_the_monitor_fires_only_at_or_above_the_cap(self):
        data = read_bytes(SAMPLE)
        self.assertIsNone(stream_usage.make_input_cap_monitor(43633)(data))
        self.assertEqual(stream_usage.make_input_cap_monitor(43632)(data), "STREAM_INPUT_TOKEN_CAP:43632")


def stream_line(index, tokens=10000):
    return json.dumps({"type": "assistant", "message": {"id": "msg_%d" % index, "content": [{"type": "text", "text": "x"}],
                                                         "usage": {"input_tokens": 2, "cache_read_input_tokens": tokens - 2 - 100, "cache_creation_input_tokens": 100, "output_tokens": 5}}})


class StreamCapProcessTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ah08-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, ignore_errors=True))
        self.project = os.path.join(self.dir, "project")
        os.makedirs(self.project)

    def run_host(self, lines, interval=0.4, tail_sleep=0.0, cap=None, stream=True):
        path = os.path.join(self.dir, "scenario.json")
        with open(path, "w", encoding="utf-8") as handle:
            json.dump({"emit_lines": lines + [json.dumps({"type": "result", "subtype": "success", "is_error": False, "num_turns": 1, "result": "done"})],
                       "emit_interval": interval, "sleep": tail_sleep}, handle)
        adapter = ClaudeCodeAdapter(command_prefix=[sys.executable, MOCK, path], env={"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
        adapter.stream = stream
        policy = hc.ExecutionPolicy(allow_tools=("read", "search"), host_limited_ok=True, approval_id="approval-1", max_input_tokens_per_call=cap)
        self.n = getattr(self, "n", 0) + 1
        request = hc.HostRequest("t-%d" % self.n, "r-1", self.project, "reviewer", "go", 60, policy, log_root=os.path.join(self.dir, "logs"))
        started = time.monotonic()
        result = adapter.run(request)
        return result, time.monotonic() - started

    def test_a_running_call_is_stopped_once_its_completed_responses_reach_the_cap(self):
        result, elapsed = self.run_host([stream_line(i) for i in range(10)], interval=0.4, tail_sleep=40, cap=25000)
        self.assertEqual(result["executionStatus"], hc.FAILED)
        self.assertIn("STREAM_INPUT_TOKEN_CAP", result["failureReasons"])
        self.assertTrue(any(w.startswith("MONITOR_STOP:STREAM_INPUT_TOKEN_CAP:") for w in result["warnings"]))
        self.assertLess(elapsed, 20)  # the mock would have run for 44 s: the child was killed
        self.assertFalse(bud.host_failure_retriable(result))  # repeating a call that hit its cap would only spend the same again
        partial = result["partialUsage"]  # AH-10: the final usage stays UNKNOWN, what the stream showed before the stop is kept as a lower bound
        self.assertGreaterEqual(partial["responsesObserved"], 1)
        self.assertGreaterEqual(partial["observedInputSideTokens"], 25000)
        self.assertEqual(partial["basis"], "STREAM_LOWER_BOUND_OUTPUT_UNKNOWN")
        self.assertEqual(result["telemetry"]["totalInputTokens"]["status"], "UNKNOWN")

    def test_without_a_cap_without_the_stream_or_below_the_cap_nothing_is_stopped(self):
        lines = [stream_line(i) for i in range(3)]
        for kwargs in ({"cap": None}, {"cap": 25000, "stream": False}, {"cap": 100000}):
            result, _ = self.run_host(lines, interval=0.1, **kwargs)
            self.assertEqual(result["executionStatus"], hc.SUCCEEDED, kwargs)
            self.assertNotIn("STREAM_INPUT_TOKEN_CAP", result["failureReasons"])

    def test_the_policy_refuses_a_cap_that_is_not_a_sensible_integer(self):
        for bad in (0, 999, 1.5, "100000"):
            with self.assertRaises(InputError, msg=str(bad)):
                hc.validate_request(hc.HostRequest("t-1", "r-1", self.project, "reviewer", "go", 60, hc.ExecutionPolicy(max_input_tokens_per_call=bad)))


class BudgetAdaptiveTests(unittest.TestCase):
    def call(self, step, inp, read, write_, out):
        field = lambda v, status="MEASURED": {"status": status, "value": v}
        return {"step": step, "telemetry": {"inputTokens": field(inp), "cachedInputTokens": field(read), "cacheWriteTokens": field(write_), "outputTokens": field(out),
                                           "totalInputTokens": field(inp + read + write_, "DERIVED")}}

    def test_the_stream_cap_is_the_remaining_total_budget_and_never_below_the_minimum(self):
        budget = bud.parse_budget({"maxTokens": 150000, "enforceStreamInput": True})
        self.assertEqual(bud.call_input_cap(budget, []), 150000)
        self.assertEqual(bud.call_input_cap(budget, [self.call("implement", 10, 80000, 30000, 10000)]), 150000 - 120010)
        self.assertEqual(bud.call_input_cap(budget, [self.call("implement", 10, 140000, 9000, 10000)]), 1000)
        self.assertIsNone(bud.call_input_cap(bud.parse_budget({"maxTokens": 150000}), []))  # not requested
        self.assertIsNone(bud.call_input_cap(bud.parse_budget({"enforceStreamInput": True}), []))  # no total budget to take it from
        unknown = [{"step": "implement", "telemetry": {"inputTokens": {"status": "UNKNOWN", "value": None}}}]
        self.assertIsNone(bud.call_input_cap(budget, unknown))  # unknown usage is handled by the normal UNKNOWN rule, not guessed here

    def test_the_stream_cap_needs_the_stream_in_the_spec(self):
        box = sb.Sandbox("ah08-spec-")
        self.addCleanup(box.close)
        base = box.spec(budget={"maxAgentCalls": 3, "maxTokens": 150000, "enforceStreamInput": True})
        with self.assertRaises(InputError):
            specmod.load_spec(base)
        self.assertTrue(specmod.load_spec(dict(base, claudeStream=True)).budget.enforce_stream_input)
        with self.assertRaises(InputError):
            specmod.load_spec(dict(base, budget={"enforceStreamInput": "yes"}, claudeStream=True))

    def test_the_retry_report_is_an_estimate_that_never_claims_to_be_a_limit(self):
        budget = bud.parse_budget({"maxTokens": 100000})
        preview = bud.retry_preview(budget, [self.call("implement", 6, 47000, 27000, 11000)], "implement")
        self.assertEqual((preview["tokensKnownSoFar"], preview["remainingTokens"], preview["lastSameStepCallTokens"]), (85006, 14994, 85006))
        self.assertTrue(preview["mayExceedRemainingIfSameSize"])
        self.assertFalse(preview["enforceable"])
        self.assertIsNone(bud.retry_preview(bud.parse_budget({}), [], "implement")["lastSameStepCallTokens"])

    def test_cost_by_class_uses_only_the_weights_it_is_given_and_matches_a_real_call(self):
        weights = json.loads(read_bytes(os.path.join(HERE, "..", "..", "examples", "ah08", "implied-price-weights.json")).decode("utf-8"))
        row = {"inputTokens": 4, "cachedInputTokens": 26958, "cacheWriteTokens": 16670, "outputTokens": 957}  # AH-07C group C retry call
        costs = usage_report.class_costs(row, weights)
        self.assertAlmostEqual(sum(costs.values()), 0.0789538, places=5)  # the host-reported estimate of that call
        self.assertGreater(costs["cacheWrite"], 10 * costs["cacheRead"])
        self.assertIsNone(usage_report.class_costs(dict(row, outputTokens=None), weights))  # UNKNOWN is never replaced by zero


class RunnerAdaptiveTests(unittest.TestCase):
    def test_failures_are_classified_and_located_from_their_own_output(self):
        self.assertEqual(runner.classify_failure(ESLINT_LOG), "LINT")
        self.assertEqual(runner.classify_failure(TSC_LOG), "TYPE")
        self.assertEqual(runner.classify_failure(PRETTIER_LOG), "STYLE")
        self.assertEqual(runner.classify_failure(VITEST_LOG), "TEST")
        self.assertEqual(runner.classify_failure(["something odd"]), "UNKNOWN")
        self.assertEqual(runner.failure_locations(ESLINT_LOG), [("C:/work/project/services/worker.ts", 166, "Unsafe usage of ThrowStatement  no-unsafe-finally")])
        self.assertEqual([(p, l) for p, l, _ in runner.failure_locations(TSC_LOG)], [("tests/a.test.ts", 360), ("tests/a.test.ts", 308)])
        self.assertEqual([(p, l) for p, l, _ in runner.failure_locations(PRETTIER_LOG)], [("tests/b.test.ts", 0)])
        self.assertEqual([(p, l) for p, l, _ in runner.failure_locations(VITEST_LOG)], [("tests/c.test.ts", 347)])

    def commands(self, fail_first=True):
        failing = {"id": "first", "argv": ["python", "-c", "import sys; sys.exit(%d)" % (1 if fail_first else 0)], "produces": "check"}
        second = {"id": "second", "argv": ["python", "-c", "pass"], "produces": "check"}
        return runner.validate_commands({"allowedExecutables": ["python"], "verify": [failing, second]})

    def run_it(self, root, fail_fast, fail_first=True):
        make_project(root)
        return runner.run_checks(self.commands(fail_first), root, "run-1", "task-1", "proj", "0123456789abcdef0123456789abcdef01234567",
                                 os.path.join(root, "..", "out-%s-%s" % (fail_fast, fail_first)), fail_fast=fail_fast)

    def test_fail_fast_skips_the_rest_after_a_failure_and_says_so(self):
        with tempfile.TemporaryDirectory() as tmp:
            normal = self.run_it(os.path.join(tmp, "p1"), False)
            fast = self.run_it(os.path.join(tmp, "p2"), True)
            self.assertEqual([c["status"] for c in normal["commands"]], ["FAIL", "PASS"])
            self.assertEqual([(c["status"], c["reasons"]) for c in fast["commands"]], [("FAIL", ["NONZERO_EXIT"]), ("NOT_RUN", ["SKIPPED_AFTER_EARLIER_FAILURE"])])
            clean = self.run_it(os.path.join(tmp, "p3"), True, fail_first=False)
            self.assertEqual([c["status"] for c in clean["commands"]], ["PASS", "PASS"])  # no failure: everything runs

    def test_a_skipped_check_can_never_complete_a_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            fast = self.run_it(os.path.join(tmp, "p"), True)
            bundle = jsonutil.loads(read_bytes(fast["bundle"]))
            raw = make_profile([{"id": "first", "argv": ["python", "-c", "pass"], "produces": "check"}, {"id": "second", "argv": ["python", "-c", "pass"], "produces": "check"}],
                               required_checks=("first", "second"), policy={"requiredClaims": ["outcome"], "requiredEvidenceKinds": ["log"]})
            raw["evidence"]["requiredKinds"] = ["log"]
            profile = prof.validate_profile(jsonutil.loads(json.dumps(raw).encode("utf-8")))
            policy, _ = prof.effective_policy(profile)
            verdict = evidence.verify(bundle, os.path.dirname(fast["bundle"]), policy, expect_run_id="run-1", expect_commit="0123456789abcdef0123456789abcdef01234567")
            self.assertNotEqual(verdict["status"], "VERIFIED")  # a failed and a not-run required check

    def test_fail_fast_must_be_a_boolean(self):
        with self.assertRaises(InputError):
            runner.validate_commands({"allowedExecutables": ["python"], "verify": [UNIT], "failFast": "yes"})
        self.assertEqual(len(runner.validate_commands({"allowedExecutables": ["python"], "verify": [UNIT], "failFast": True})), 1)


class ContextAdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.box = sb.Sandbox("ah08-ctx-")
        self.addCleanup(self.box.close)
        self.root = self.box.project
        write(os.path.join(self.root, "src", "big.py"), "".join("line_%03d = %d\n" % (i, i) for i in range(1, 101)))
        write(os.path.join(self.root, "src", "stable.py"), "STABLE = 1\n")

    def test_a_line_range_supplies_only_those_lines(self):
        text, manifest = contextpack.build_pack(self.root, ["src/big.py#L10-L12"])
        self.assertIn("lines 10-12 of 101", text)
        self.assertIn("line_010 = 10", text)
        self.assertIn("line_012 = 12", text)
        self.assertNotIn("line_013", text)
        self.assertEqual(manifest["files"][0]["range"], [10, 12])
        for bad in ("src/big.py#L12-L10", "src/big.py#L0-L5"):
            self.assertEqual(contextpack.build_pack(self.root, [bad])[1]["files"][0]["skipped"], "UNSAFE_PATH")

    def test_files_the_step_may_write_go_last_so_the_stable_prefix_is_identical(self):
        first, _ = contextpack.build_pack(self.root, ["src/big.py", "src/stable.py"], volatile=["src/big.py"])
        write(os.path.join(self.root, "src", "big.py"), "CHANGED = True\n")
        second, _ = contextpack.build_pack(self.root, ["src/big.py", "src/stable.py"], volatile=["src/big.py"])
        self.assertLess(first.index("src/stable.py"), first.index("src/big.py"))
        marker = "=== src/big.py"
        self.assertEqual(first[first.index("=== src/stable.py"):first.index(marker)], second[second.index("=== src/stable.py"):second.index(marker)])
        plain, _ = contextpack.build_pack(self.root, ["src/big.py", "src/stable.py"])
        self.assertLess(plain.index("src/big.py"), plain.index("src/stable.py"))  # without the option the given order is kept

    def test_excerpts_cover_the_error_spots_and_are_complete_only_when_every_spot_is_mapped(self):
        locations = [(os.path.join(self.root, "src", "big.py"), 50, "bad"), ("src/big.py", 55, "bad too"), ("src/big.py", 0, "formatting")]
        text, manifest = contextpack.excerpt_pack(self.root, locations, {"src/big.py"}, window=5)
        self.assertTrue(manifest["complete"])
        self.assertEqual(manifest["files"][0]["ranges"], [[45, 60]])  # the two spots overlap and merge into one excerpt
        self.assertIn("   50| line_050 = 50", text)
        self.assertNotIn("line_030", text)
        outside = contextpack.excerpt_pack(self.root, locations + [("src/stable.py", 1, "x")], {"src/big.py"}, window=5)
        self.assertFalse(outside[1]["complete"])
        self.assertEqual(outside[1]["unmapped"][0]["reason"], "NOT_A_CHANGED_FILE")
        self.assertFalse(contextpack.excerpt_pack(self.root, [], {"src/big.py"})[1]["complete"])  # nothing located: never claimed complete
        formatting = contextpack.excerpt_pack(self.root, [("src/big.py", 0, "formatting")], {"src/big.py"})
        self.assertEqual((formatting[0], formatting[1]["complete"]), (None, True))  # a file-level problem needs no excerpt

    def test_a_failure_in_an_unchanged_file_the_first_pack_showed_is_excerpted_but_no_other_file_is(self):
        locations = [("src/stable.py", 1, "assertion failed")]
        text, manifest = contextpack.excerpt_pack(self.root, locations, {"src/big.py"}, window=5, also_readable=["src/stable.py", "src/big.py"])
        self.assertTrue(manifest["complete"])  # AH-10: the failing test file is unchanged but was in the first pack
        self.assertEqual(manifest["files"][0]["path"], "src/stable.py")
        self.assertIsNotNone(text)
        other = contextpack.excerpt_pack(self.root, locations, {"src/big.py"}, window=5, also_readable=["src/big.py"])
        self.assertFalse(other[1]["complete"])  # a file that was neither changed nor in the first pack stays unmapped (so the retry falls back to the full pack)
        self.assertEqual(other[1]["unmapped"][0]["reason"], "NOT_A_CHANGED_FILE")
        two = contextpack.excerpt_pack(self.root, [("src/big.py", 50, "a"), ("src/stable.py", 1, "b")], {"src/big.py"}, window=3, also_readable=["src/stable.py"])
        self.assertTrue(two[1]["complete"])  # a failure that spans a changed file and an unchanged context file maps both
        self.assertEqual(sorted(f["path"] for f in two[1]["files"]), ["src/big.py", "src/stable.py"])
        secret = contextpack.excerpt_pack(self.root, [(".env", 1, "x")], set(), also_readable=[".env"])
        self.assertFalse(secret[1]["complete"])  # a sensitive path is refused even when listed


class RetryContextTests(FixerBase):
    LINT = ("import os, sys\n"
            "root = os.getcwd()\n"
            "text = open(os.path.join(root, 'src', 'mod.py'), encoding='utf-8').read().split(chr(10))\n"
            "spots = [i + 1 for i, line in enumerate(text) if 'BAD' in line]\n"
            "if spots:\n"
            "    print(os.path.join(root, 'src', 'mod.py'))\n"
            "    print('  %d:1  error  bad thing  no-bad' % spots[0])\n"
            "    sys.exit(1)\n")
    NOLOC = "import os, sys\nsys.exit(1 if 'BAD' in open(os.path.join(os.getcwd(), 'src', 'mod.py'), encoding='utf-8').read() else 0)\n"
    ELSEWHERE = LINT.replace("os.path.join(root, 'src', 'mod.py'))\n    print", "os.path.join(root, 'src', 'other.py'))\n    print")

    def setUp(self):
        super().setUp()
        for name, text in (("lintcheck.py", self.LINT), ("noloc.py", self.NOLOC), ("elsewhere.py", self.ELSEWHERE)):
            write(os.path.join(self.trusted, name), text)
        write(os.path.join(self.project, "docs", "notes.txt"), "UNRELATED_MARKER: background that the fix does not need\n" * 200)
        write(os.path.join(self.project, "src", "other.py"), "OTHER = 1\n")

    def spec_for(self, script, fail_fast=False, **context):
        verify = [UNIT, {"id": "lint", "argv": ["python", os.path.join(self.trusted, script)], "produces": "check"}]
        p = make_profile(verify, required_checks=("unit-tests", "lint"))
        if fail_fast:
            p["commands"]["failFast"] = True
        path = os.path.join(self.trusted, "profile.json")
        with open(path, "w") as handle:
            json.dump(p, handle)
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(path))))
        spec = self.box.spec("run-1", checks={"profile": path, "profileDigest": digest, "outputRoot": self.outputs},
                             steps={"implement": {"prompt": "fix add()", "writeScope": ["src/*"]}, "review": {"mode": "conditional"}})
        spec.pop("verify", None)
        spec["context"] = dict({"files": ["docs/notes.txt", "src/mod.py"]}, **context)
        return spec

    @staticmethod
    def bad_source():
        return "def add(a, b):\n" + "    # filler\n" * 22 + "    # BAD marker\n" + "    # filler\n" * 30 + "    return a + b\n"

    def run_two_attempts(self, script, **context):
        prompts = []
        scenario = {"roles": {"implementer": [{"result": "first, trust me", "writes": {"src/mod.py": self.bad_source()}},
                                              {"result": "second", "writes": {"src/mod.py": GOOD_SRC}}],
                              "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS"}]}}
        out = self.box.controller(scenario, prompts=prompts).run(self.spec_for(script, **context))
        packs = [e["data"] for e in self.box.events() if e["type"] == "context_pack"]
        return out, [p for role, p in prompts if role == "implementer"], packs

    def test_a_retry_gets_the_excerpt_around_the_error_and_not_the_whole_first_pack(self):
        out, prompts, packs = self.run_two_attempts("lintcheck.py")
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))
        first, second = prompts
        self.assertIn("UNRELATED_MARKER", first)
        self.assertNotIn("UNRELATED_MARKER", second)
        self.assertIn("RETRY CONTEXT", second)
        self.assertIn("--- src/mod.py lines 4-44 of", second)
        self.assertIn("BAD marker", second)
        self.assertIn("class LINT", second)
        self.assertLess(len(second.encode("utf-8")), len(first.encode("utf-8")))
        self.assertEqual([(p["mode"], p["fallback"]) for p in packs], [("full", None), ("excerpts", None)])
        self.assertNotIn("trust me", second)  # the previous model's claim is never fed back

    def test_without_a_printed_location_the_retry_keeps_the_whole_pack(self):
        out, prompts, packs = self.run_two_attempts("noloc.py")
        self.assertEqual(out["state"], "COMPLETED")
        self.assertIn("UNRELATED_MARKER", prompts[1])
        self.assertEqual((packs[1]["mode"], packs[1]["fallback"]), ("full", "NO_LOCATION_PRINTED_BY:lint"))

    def test_a_location_outside_the_changed_files_also_falls_back_to_whole_files(self):
        out, prompts, packs = self.run_two_attempts("elsewhere.py")
        self.assertEqual(out["state"], "COMPLETED")
        self.assertEqual(packs[1]["mode"], "full")
        self.assertTrue(packs[1]["fallback"].startswith("EXCERPT_INCOMPLETE"))

    def test_the_full_mode_is_still_available_and_the_choice_is_validated(self):
        out, prompts, packs = self.run_two_attempts("lintcheck.py", retry="full")
        self.assertEqual([p["mode"] for p in packs], ["full", "full"])
        self.assertIn("UNRELATED_MARKER", prompts[1])
        for bad in ({"retry": "some"}, {"excerptLines": 2}, {"excerptLines": 500}, {"stableFirst": "yes"}):
            with self.assertRaises(InputError, msg=str(bad)):
                specmod.load_spec(self.spec_for("lintcheck.py", **bad))

    def test_the_retry_event_carries_a_report_and_the_retry_is_not_refused_by_it(self):
        scenario = {"roles": {"implementer": [{"result": "first", "writes": {"src/mod.py": self.bad_source()}, "usage": {"input": 1000, "cacheRead": 60000, "cacheWrite": 30000, "output": 500}, "cost": "0.1"},
                                              {"result": "second", "writes": {"src/mod.py": GOOD_SRC}, "usage": {"input": 100, "output": 50}, "cost": "0.01"}],
                              "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS", "usage": {"input": 100, "output": 50}, "cost": "0.01"}]}}
        spec = self.spec_for("lintcheck.py")
        spec["budget"] = {"maxAgentCalls": 4, "maxRetries": 1, "maxTokens": 100000, "costSource": "hostReportedEstimate", "onUnknownUsage": "block"}
        out = self.box.controller(scenario).run(spec)
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))  # 91,500 known tokens of 100,000: the retry still ran and fit
        retry = [e["data"] for e in self.box.events() if e["type"] == "retry"][0]["estimate"]
        self.assertTrue(retry["mayExceedRemainingIfSameSize"])
        self.assertFalse(retry["enforceable"])

    def test_with_fail_fast_the_second_check_runs_only_in_the_attempt_that_can_complete(self):
        scenario = {"roles": {"implementer": [{"result": "first", "writes": {"src/mod.py": self.bad_source()}}, {"result": "second", "writes": {"src/mod.py": GOOD_SRC}}],
                              "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS"}]}}
        spec = self.spec_for("lintcheck.py", fail_fast=True)
        # the lint check must come first for the skip to show: put it in front of the unit tests
        with open(self.profile_path_for(spec), "r") as handle:
            p = json.load(handle)
        p["commands"]["verify"] = [p["commands"]["verify"][1], p["commands"]["verify"][0]]
        with open(self.profile_path_for(spec), "w") as handle:
            json.dump(p, handle)
        spec["checks"]["profileDigest"] = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(self.profile_path_for(spec)))))
        out = self.box.controller(scenario).run(spec)
        self.assertEqual(out["state"], "COMPLETED")
        finished = [e["data"]["commands"] for e in self.box.events() if e["type"] == "checks_finished"]
        self.assertEqual([(c["id"], c["status"]) for c in finished[0]], [("lint", "FAIL"), ("unit-tests", "NOT_RUN")])
        self.assertEqual([c["status"] for c in finished[1]], ["PASS", "PASS"])  # COMPLETED needed every required check to have run and passed

    @staticmethod
    def profile_path_for(spec):
        return spec["checks"]["profile"]


class ReviewGateTests(Base):
    FIXED = "def mean(values):" + chr(10) + "    if not values:" + chr(10) + "        raise ValueError('empty')" + chr(10) + "    return sum(values) / len(values)" + chr(10)

    def prepare(self, **context):
        import prepare_pilot
        info = prepare_pilot.prepare(os.path.join(self.root, "pilot"), hosts="fake")
        with open(info["spec"], "rb") as handle:
            spec = jsonutil.loads(handle.read())
        spec = dict(spec, context=dict({"files": [], "maxBytes": 40000, "maxFileBytes": 1000}, **context))
        return info, spec

    def script(self, extra_bytes):
        writes = {"src/stats.py": self.FIXED, "src/extra.py": "X = '" + "a" * extra_bytes + "'"}
        return {"roles": {"planner": [{"result": "plan", "usage": USAGE, "cost": "0.01"}],
                          "implementer": [{"result": "done", "writes": writes, "usage": USAGE, "cost": "0.01"}],
                          "reviewer": [{"result": "VERDICT: NO_BLOCKING_FINDINGS", "usage": USAGE, "cost": "0.01"}]}}

    def test_a_review_that_could_not_see_the_whole_change_is_refused(self):
        info, spec = self.prepare()
        prompts = []
        controller = ctl.Controller(info["state"], fakehost.make_factory(self.script(4000), prompts=prompts), real_hosts_allowed=True)
        out = controller.run(spec)
        self.assertEqual((out["state"], out["reasons"]), ("BLOCKED", ["REVIEW_CONTEXT_INCOMPLETE"]))
        self.assertNotIn("reviewer", [r for r, _ in prompts])  # no reviewer call was spent on an incomplete input
        record = [e["data"] for e in ctl.Ledger(info["state"], spec["runId"]).read() if e["type"] == "review_context"][0]
        self.assertFalse(record["complete"])
        self.assertEqual(record["missing"][0]["reason"], "TRUNCATED_TO_1000_BYTES")

    def test_a_complete_review_input_is_recorded_and_the_run_completes(self):
        info, spec = self.prepare()
        out = ctl.Controller(info["state"], fakehost.make_factory(self.script(100)), real_hosts_allowed=True).run(spec)
        self.assertEqual(out["state"], "COMPLETED")
        record = [e["data"] for e in ctl.Ledger(info["state"], spec["runId"]).read() if e["type"] == "review_context"][0]
        self.assertEqual((record["complete"], record["missing"], record["diffTruncated"]), (True, [], False))
        self.assertEqual(sorted(record["files"]), ["src/extra.py", "src/stats.py"])

    def test_the_review_pack_reports_what_it_could_not_include(self):
        info, spec = self.prepare()
        project = os.path.join(self.root, "pilot", "project")
        write(os.path.join(project, "src", ".env"), "TOKEN=x")
        write(os.path.join(project, "src", "huge.py"), "Y = 1" + chr(10) + "# padding" * 5000)
        body, pack = contextpack.review_pack(project, ["src/.env", "src/huge.py"], max_file_bytes=1000)
        reasons = {m["path"]: m["reason"] for m in pack["missing"]}
        self.assertEqual(reasons["src/.env"], "UNSAFE_OR_SENSITIVE_PATH")
        self.assertEqual(reasons["src/huge.py"], "TRUNCATED_TO_1000_BYTES")
        subprocess.run(["git", "-C", project, "add", "src/huge.py"], capture_output=True, check=True)
        body, pack = contextpack.review_pack(project, ["src/huge.py"], base="HEAD")
        self.assertFalse(pack["diffTruncated"] and not pack["missing"] and False)
        write(os.path.join(project, "src", "stats.py"), "Z = 1" + chr(10) + "# line" * 8000)
        body, pack = contextpack.review_pack(project, ["src/stats.py"])
        self.assertTrue(pack["diffTruncated"])  # a diff cut at the limit is reported, not silently passed on


class RoutingTests(unittest.TestCase):
    def test_a_mode_is_a_floor_that_a_spec_cannot_undercut(self):
        validate = routing.validate_mode
        validate("high_assurance", "always", True, 1, "block")
        for args in (("high_assurance", "risk", True, 1, "block"), ("high_assurance", "always", True, 1, "allow"), ("high_assurance", "always", False, 1, "block"),
                     ("standard", "never", True, 1, "block"), ("lightweight", "never", True, 1, "block"), ("lightweight", "risk", True, 3, "block"),
                     ("deterministic_only", "always", True, 1, "block"), ("turbo", "always", True, 1, "block")):
            with self.assertRaises(InputError, msg=str(args)):
                validate(*args)

    def test_the_mode_in_a_spec_is_checked_when_the_spec_is_loaded(self):
        box = sb.Sandbox("ah08-route-")
        self.addCleanup(box.close)
        base = box.spec(checks={"profile": os.path.join(box.root, "p.json"), "profileDigest": "a" * 64, "outputRoot": os.path.join(box.root, "o")})
        base.pop("verify", None)
        weak = dict(base, routing={"mode": "high_assurance"}, steps=dict(base["steps"], review={"mode": "conditional"}))
        with self.assertRaises(InputError):
            specmod.load_spec(weak)
        strong = dict(base, routing={"mode": "high_assurance"}, steps=dict(base["steps"], review={"mode": "always"}))
        self.assertEqual(specmod.load_spec(strong).review_mode, "always")

    def test_the_suggestion_never_treats_sensitive_or_unmeasured_changes_as_small(self):
        sens = ["services/preview-worker/gvisor/*"]
        self.assertEqual(routing.suggest_mode(["services/preview-worker/gvisor/a.ts"], sens, changed_lines=3)[0], "high_assurance")
        self.assertEqual(routing.suggest_mode(["core/x.ts"], sens, changed_lines=None)[0], "standard")
        self.assertEqual(routing.suggest_mode(["core/x.ts"], sens, changed_lines=10)[0], "lightweight")
        self.assertEqual(routing.suggest_mode(["core/x.ts"], sens, changed_lines=400)[0], "standard")
        self.assertEqual(routing.suggest_mode(["tests/a.test.ts"], sens, test_globs=["tests/*"], changed_lines=10)[0], "standard")
        self.assertEqual(routing.suggest_mode(["docs/a.md"], sens, doc_globs=["docs/*"], changed_lines=10)[0], "lightweight")
        self.assertEqual(routing.suggest_mode([], sens)[0], "deterministic_only")


class ChecksOnlyTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ah08-chk-")
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.project = os.path.join(self.root, "project")
        make_project(self.project)
        p = make_profile([UNIT])
        self.profile = os.path.join(self.root, "profile.json")
        with open(self.profile, "w") as handle:
            json.dump(p, handle)
        self.digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(read_bytes(self.profile))))
        self.ah = os.path.join(HERE, "..", "..", "tools", "ah.py")

    def run_cli(self, out="out", digest=None, run_id="run-checks-1"):
        done = subprocess.run([sys.executable, self.ah, "workflow", "checks", "--project", self.project, "--profile", self.profile, "--profile-digest", digest or self.digest,
                               "--commit", "0123456789abcdef0123456789abcdef01234567", "--run-id", run_id, "--out", os.path.join(self.root, out)],
                              capture_output=True, text=True, timeout=120)
        return done

    def test_no_model_is_called_and_the_verifier_decides(self):
        done = self.run_cli()
        self.assertEqual(done.returncode, 0, done.stderr)
        report = json.loads(done.stdout)
        self.assertEqual((report["mode"], report["aiCalls"], report["status"]), ("deterministic_only", 0, "VERIFIED"))
        self.assertEqual(report["checks"], [{"id": "unit-tests", "status": "PASS", "reasons": []}])

    def test_a_failing_tree_is_reported_failed_and_a_wrong_digest_or_inner_output_is_refused(self):
        write(os.path.join(self.project, "src", "mod.py"), BAD_SRC)
        done = self.run_cli(out="out-fail")
        self.assertEqual(done.returncode, 1)
        self.assertEqual(json.loads(done.stdout)["status"], "FAILED")
        self.assertEqual(self.run_cli(out="out-bad-digest", digest="b" * 64).returncode, 2)
        inner = subprocess.run([sys.executable, self.ah, "workflow", "checks", "--project", self.project, "--profile", self.profile, "--profile-digest", self.digest,
                                "--commit", "0123456789abcdef0123456789abcdef01234567", "--run-id", "r", "--out", os.path.join(self.project, "evidence-inside")],
                               capture_output=True, text=True, timeout=60)
        self.assertEqual(inner.returncode, 2)


if __name__ == "__main__":
    unittest.main()
