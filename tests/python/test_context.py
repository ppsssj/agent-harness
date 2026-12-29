"""AH-07B: context packs, trace summary, finer budgets, risk-based review routing, usage report. Offline; no AI call."""
import json
import os
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))

import sandbox as sb  # noqa: E402
from agent_harness import contextpack, trace  # noqa: E402
from agent_harness.hosts import contract as hc  # noqa: E402
from agent_harness.hosts.claude import ClaudeCodeAdapter  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import budget as bud, spec as specmod, usage_report  # noqa: E402
from test_runner import write  # noqa: E402


def stream(*events):
    return ("\n".join(json.dumps(e) for e in events) + "\n").encode("utf-8")


def assistant(mid, blocks, usage=None):
    msg = {"id": mid, "content": blocks}
    if usage is not None:
        msg["usage"] = usage
    return {"type": "assistant", "message": msg, "uuid": "u-" + mid + str(len(blocks))}


def use(block_id, name):
    return {"type": "tool_use", "id": block_id, "name": name, "input": {}}


def result(block_id, text):
    return {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": block_id, "content": text}]}, "uuid": "r-" + block_id}


class TraceTests(unittest.TestCase):
    def test_turns_tools_and_context_growth_are_counted_once_per_message(self):
        data = stream(
            {"type": "system", "subtype": "init"},
            assistant("m1", [use("t1", "Read")], {"input_tokens": 3, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 50, "output_tokens": 10}),
            assistant("m1", [use("t2", "Grep")], {"input_tokens": 3, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 50, "output_tokens": 10}),  # same message, 2nd block
            result("t1", "x" * 500), result("t2", "y" * 20),
            assistant("m2", [use("t3", "Edit")], {"input_tokens": 2, "cache_read_input_tokens": 160, "cache_creation_input_tokens": 40, "output_tokens": 30}),
            result("t3", "ok"),
            {"type": "result", "subtype": "success"})
        t = trace.summarize_claude_stream(data)
        self.assertTrue(t["available"])
        self.assertEqual(t["modelResponses"]["value"], 2)  # not 3: the repeated message id is one response
        self.assertEqual((t["toolCalls"]["value"], t["toolCallsByName"]), (3, {"Edit": 1, "Grep": 1, "Read": 1}))
        self.assertEqual(t["toolResultChars"]["value"], 522)
        self.assertEqual(t["toolResultsByName"]["Read"]["maxChars"], 500)
        self.assertEqual((t["firstContextTokens"]["value"], t["lastContextTokens"]["value"]), (153, 202))
        self.assertEqual(t["sumOfContextTokens"]["value"], 355)  # the sum of what each response read, not distinct content

    def test_missing_pieces_are_unknown_never_zero(self):
        t = trace.summarize_claude_stream(stream(assistant("m1", [use("t1", "Read")]), {"type": "result"}))
        self.assertEqual(t["firstContextTokens"]["status"], "UNKNOWN")
        self.assertIsNone(t["firstContextTokens"]["value"])
        self.assertEqual(t["toolResultChars"]["status"], "UNKNOWN")  # a tool ran but no result text is in the stream
        self.assertFalse(trace.summarize_claude_stream(stream({"type": "result", "result": "single json mode"}))["available"])
        self.assertFalse(trace.summarize_claude_stream(b"not json at all")["available"])

    def test_claude_adapter_asks_for_a_stream_only_when_told_to(self):
        policy = hc.ExecutionPolicy(allow_tools=("read",), approval_id="a-1")
        request = hc.HostRequest("t", "r", ".", "reviewer", "x", 30, policy)
        plain = ClaudeCodeAdapter().build_argv(request, ".")[0]
        self.assertEqual(plain[plain.index("--output-format") + 1], "json")
        self.assertNotIn("--verbose", plain)
        adapter = ClaudeCodeAdapter()
        adapter.stream = True
        argv = adapter.build_argv(request, ".")[0]
        self.assertEqual(argv[argv.index("--output-format") + 1], "stream-json")
        self.assertIn("--verbose", argv)


class PackTests(unittest.TestCase):
    def setUp(self):
        self.box = sb.Sandbox("ah07b-")
        self.addCleanup(self.box.close)
        self.root = self.box.project
        write(os.path.join(self.root, "src", "a.py"), "def a():\n    return 1\n")
        write(os.path.join(self.root, "src", "big.py"), "x = 1\n" * 5000)
        write(os.path.join(self.root, ".env"), "TOKEN=abc\n")
        fake_key = "sk-ant-" + "api03-" + "A" * 32  # assembled at run time so no key-shaped literal sits in the source
        write(os.path.join(self.root, "src", "token.py"), 'KEY = "%s"\n' % fake_key)
        with open(os.path.join(self.root, "src", "bin.dat"), "wb") as handle:
            handle.write(b"\x00\x01\x02")

    def test_selected_files_are_included_with_a_manifest(self):
        text, manifest = contextpack.build_pack(self.root, ["src/a.py"])
        self.assertIn("def a():", text)
        self.assertIn("=== src/a.py (", text)
        entry = manifest["files"][0]
        self.assertTrue(entry["included"] and len(entry["sha256"]) == 64 and entry["bytes"] == 22)
        self.assertEqual(manifest["sha256"], contextpack.build_pack(self.root, ["src/a.py"])[1]["sha256"])  # deterministic

    def test_unsafe_sensitive_binary_and_missing_files_are_never_included(self):
        text, manifest = contextpack.build_pack(self.root, [".env", "../x", "/etc/passwd", "src/bin.dat", "src/none.py", "src\\a.py", "src/a.py"])
        why = {e["path"]: e["skipped"] for e in manifest["files"]}
        self.assertEqual(why[".env"], "SENSITIVE_NAME")
        self.assertEqual((why["../x"], why["/etc/passwd"], why["src\\a.py"]), ("UNSAFE_PATH",) * 3)
        self.assertEqual(why["src/bin.dat"], "NOT_TEXT")
        self.assertEqual(why["src/none.py"], "NOT_A_REGULAR_FILE_INSIDE_THE_PROJECT")
        self.assertNotIn("TOKEN=abc", text)
        self.assertEqual(manifest["omitted"].count("src/a.py"), 0)

    def test_secret_patterns_are_redacted_and_sizes_are_bounded(self):
        text, _ = contextpack.build_pack(self.root, ["src/token.py"])
        self.assertNotIn("AAAAAAAAAAAAAAAA", text)
        text, manifest = contextpack.build_pack(self.root, ["src/big.py", "src/a.py"], max_bytes=20000, max_file_bytes=4000)
        self.assertTrue(manifest["files"][0]["truncated"])
        self.assertIn("[TRUNCATED to 4000 bytes]", text)
        self.assertLessEqual(manifest["bytes"], 20000)
        tiny, small = contextpack.build_pack(self.root, ["src/big.py", "src/a.py"], max_bytes=50, max_file_bytes=4000)
        self.assertEqual(small["omitted"], ["src/big.py", "src/a.py"])
        self.assertTrue(all(e["skipped"] == "PACK_SIZE_LIMIT" for e in small["files"]))

    def test_redaction_is_announced_to_the_reader_and_counted(self):
        text, manifest = contextpack.build_pack(self.root, ["src/token.py", "src/a.py"])
        self.assertEqual(manifest["redactions"], 1)
        self.assertEqual([e["redactions"] for e in manifest["files"]], [1, 0])
        self.assertIn("shown as [REDACTED]", text)
        self.assertIn("Never treat [REDACTED] as source code", text)
        plain, clean = contextpack.build_pack(self.root, ["src/a.py"])
        self.assertEqual(clean["redactions"], 0)
        self.assertNotIn("[REDACTED]", plain)
        self.assertNotIn("NOTE:", plain)

    def test_the_reviewer_is_told_when_the_material_was_redacted(self):
        from agent_harness import roles
        noisy = roles.build_reviewer_prompt("task", ["x"], "VERIFIED", diff_text="diff body", redactions=2)
        self.assertIn("REDACTION NOTICE", noisy)
        self.assertIn("2 secret-like value(s)", noisy)
        self.assertIn("do not guess what it hides", noisy)
        self.assertNotIn("REDACTION NOTICE", roles.build_reviewer_prompt("task", ["x"], "VERIFIED", diff_text="diff body"))

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", self.root, *args], capture_output=True, text=True, check=True)

    def test_review_pack_shows_new_files_that_a_plain_diff_would_miss(self):
        self.git("init", "-q")
        self.git("add", "src/a.py")
        self.git("commit", "-q", "-m", "x")
        write(os.path.join(self.root, "src", "a.py"), "def a():\n    return 2\n")
        write(os.path.join(self.root, "src", "new.py"), "def fresh():\n    return 'brand new'\n")
        body, info = contextpack.review_pack(self.root, ["src/a.py", "src/new.py"])
        self.assertEqual((info["tracked"], info["new"]), (["src/a.py"], ["src/new.py"]))
        self.assertIn("-    return 1", body)
        self.assertIn("+    return 2", body)
        self.assertIn("brand new", body)  # the new file's full text
        from agent_harness.workflow import controller
        plain = controller.git_diff_text(self.root, ["src/a.py", "src/new.py"])
        self.assertNotIn("brand new", plain)  # the old reviewer input never contained it
        self.assertEqual(contextpack.changed_line_count(self.root, ["src/a.py", "src/new.py"]), 2 + 2)  # 1 added + 1 deleted, plus 2 lines of new file


    def test_the_review_pack_redacts_the_diff_and_counts_it(self):
        self.git("init", "-q")
        self.git("add", "src/a.py")
        self.git("commit", "-q", "-m", "x")
        fake_key = "sk-ant-" + "api03-" + "B" * 32
        write(os.path.join(self.root, "src", "a.py"), 'KEY = "%s"\n' % fake_key)
        body, info = contextpack.review_pack(self.root, ["src/a.py"])
        self.assertNotIn("B" * 16, body)
        self.assertIn("[REDACTED]", body)
        self.assertEqual(info["redactions"], 1)

    def test_the_review_diff_limit_is_a_parameter_and_an_overflow_is_reported(self):
        self.git("init", "-q")
        self.git("add", "src/a.py")
        self.git("commit", "-q", "-m", "x")
        write(os.path.join(self.root, "src", "a.py"), "".join("value_%d = %d" % (i, i) + chr(10) for i in range(3000)))
        _, small = contextpack.review_pack(self.root, ["src/a.py"])
        self.assertTrue(small["diffTruncated"])  # default 24,000 characters: reported, never silent
        body, large = contextpack.review_pack(self.root, ["src/a.py"], diff_limit=200000)
        self.assertFalse(large["diffTruncated"])
        self.assertIn("value_2999 = 2999", body)


class BudgetTests(unittest.TestCase):
    def call(self, step, inp, cache_read, cache_write, out):
        total = inp + cache_read + cache_write
        field = lambda v, status="MEASURED": {"status": status, "value": v}
        return {"step": step, "telemetry": {"inputTokens": field(inp), "cachedInputTokens": field(cache_read), "cacheWriteTokens": field(cache_write),
                                           "outputTokens": field(out), "totalInputTokens": field(total, "DERIVED")}}

    def test_each_policy_is_independent_and_cache_reads_stay_in_the_total(self):
        calls = [self.call("implement", 10, 9000, 500, 800)]  # total 10,310; uncached 510; output 800
        total_only = bud.parse_budget({"maxTokens": 10000})
        self.assertIn("TOKEN_BUDGET_EXHAUSTED", bud.check_before_call(total_only, 1, 0, calls, 60)[0])
        uncached_ok = bud.parse_budget({"maxUncachedInputTokens": 1000, "maxOutputTokens": 2000})
        self.assertEqual(bud.check_before_call(uncached_ok, 1, 0, calls, 60)[0], [])  # a huge cache read does not trip these
        uncached_bad = bud.parse_budget({"maxUncachedInputTokens": 510, "maxOutputTokens": 800})
        self.assertEqual(bud.check_before_call(uncached_bad, 1, 0, calls, 60)[0], ["OUTPUT_TOKEN_BUDGET_EXHAUSTED", "UNCACHED_INPUT_BUDGET_EXHAUSTED"])

    def test_step_cap_applies_only_to_its_own_step(self):
        calls = [self.call("implement", 10, 9000, 500, 800)]
        b = bud.parse_budget({"stepMaxTokens": {"implement": 10000, "review": 10000}})
        self.assertEqual(bud.check_before_call(b, 1, 0, calls, 60, step="implement")[0], ["STEP_TOKEN_BUDGET_EXHAUSTED"])
        self.assertEqual(bud.check_before_call(b, 1, 0, calls, 60, step="review")[0], [])

    def test_unknown_usage_still_blocks_every_cap_and_is_never_zero(self):
        calls = [{"step": "implement", "telemetry": {"inputTokens": {"status": "UNKNOWN", "value": None}}}]
        for cfg in ({"maxOutputTokens": 5}, {"maxUncachedInputTokens": 5}, {"stepMaxTokens": {"implement": 5}}):
            reasons = bud.check_before_call(bud.parse_budget(cfg), 1, 0, calls, 60, step="implement")[0]
            self.assertTrue(reasons and all(r.endswith("UNVERIFIABLE") for r in reasons), (cfg, reasons))
        allowed = bud.parse_budget({"maxOutputTokens": 5, "onUnknownUsage": "allow"})
        self.assertEqual(bud.check_before_call(allowed, 1, 0, calls, 60)[0], [])

    def test_prompt_size_is_enforced_before_the_call(self):
        b = bud.parse_budget({"maxPromptBytes": 2048})
        self.assertEqual(bud.check_before_call(b, 0, 0, [], 60, step="implement", prompt_bytes=2049)[0], ["PROMPT_TOO_LARGE"])
        self.assertEqual(bud.check_before_call(b, 0, 0, [], 60, step="implement", prompt_bytes=2048)[0], [])

    def test_invalid_budget_fields_are_refused(self):
        for bad in ({"stepMaxTokens": {"deploy": 5}}, {"stepMaxTokens": {"implement": 0}}, {"maxPromptBytes": 10}, {"maxOutputTokens": "9"}, {"nope": 1}):
            with self.assertRaises(InputError, msg=str(bad)):
                bud.parse_budget(bad)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.box = sb.Sandbox("ah07b-wf-")
        self.addCleanup(self.box.close)
        write(os.path.join(self.box.project, "src", "ctx.py"), "CONTRACT = 'worker-log-v1'\n" + "# padding\n" * 300)

    def run_it(self, script, **over):
        prompts = []
        out = self.box.controller(script, prompts=prompts).run(self.box.spec(**over))
        return out, prompts

    def types(self):
        return [e["type"] for e in self.box.events()]

    def test_the_implementer_gets_the_pack_and_the_manifest_is_recorded(self):
        out, prompts = self.run_it({"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}, context={"files": ["src/ctx.py", ".env"]})
        self.assertEqual(out["state"], "COMPLETED")
        implementer = [p for role, p in prompts if role == "implementer"][0]
        self.assertIn("CONTRACT = 'worker-log-v1'", implementer)
        event = [e["data"] for e in self.box.events() if e["type"] == "context_pack"][0]
        self.assertEqual([(f["path"], f["included"]) for f in event["files"]], [(".env", False), ("src/ctx.py", True)])  # files the step may write are ordered last
        self.assertEqual(event["omitted"], [".env"])

    def test_the_pack_is_recorded_once_even_when_the_step_restarts_after_an_approval_pause(self):
        spec = self.box.spec(context={"files": ["src/ctx.py"]}, gates=[{"action": "rerun_interrupted_step", "target": "implement:implementer", "before": "implement"}])
        controller = self.box.controller({"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}})
        first = controller.run(spec)
        self.assertEqual(first["state"], "APPROVAL_REQUIRED")
        digest = first["pendingApproval"]["digest"]
        controller.approve("run-1", digest, "tester", "")
        controller.resume(spec)
        self.assertEqual(self.types().count("context_pack"), 1)

    def test_a_prompt_over_the_byte_cap_stops_before_any_call(self):
        out, prompts = self.run_it({"roles": {"implementer": [sb.impl()]}}, context={"files": ["src/ctx.py"]}, budget={"maxAgentCalls": 4, "maxPromptBytes": 1024})
        self.assertEqual((out["state"], out["reasons"], out["agentCalls"]), ("BLOCKED", ["PROMPT_TOO_LARGE"], 0))
        self.assertEqual(prompts, [])

    def test_risk_review_is_skipped_only_when_no_trigger_applies(self):
        spec_kwargs = {"steps": {"review": {"mode": "risk", "requireGlobs": ["services/*"]}}}
        out, prompts = self.run_it({"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}, **spec_kwargs)
        self.assertEqual(out["state"], "COMPLETED")
        self.assertEqual([r for r, _ in prompts], ["implementer"])  # no reviewer call
        review = [e["data"] for e in self.box.events() if e["type"] == "review"][0]
        self.assertEqual((review["skipped"], review["reason"], review["required"]), (True, "NO_RISK_TRIGGER", False))

    def test_risk_review_is_mandatory_for_a_sensitive_path_and_when_size_is_unmeasurable(self):
        out, prompts = self.run_it({"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}, steps={"review": {"mode": "risk", "requireGlobs": ["src/*"]}})
        self.assertEqual([r for r, _ in prompts], ["implementer", "reviewer"])
        trig = [e["data"] for e in self.box.events() if e["type"] == "review_triggers"][0]["triggers"]
        self.assertEqual(trig, ["SENSITIVE_PATH:src/*"])
        other = sb.Sandbox("ah07b-wf2-")
        self.addCleanup(other.close)
        prompts2 = []
        out2 = other.controller({"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}, prompts=prompts2).run(
            other.spec(steps={"review": {"mode": "risk", "minChangedLines": 500}}))
        self.assertEqual([r for r, _ in prompts2], ["implementer", "reviewer"])  # commit check none: size unknown counts as large
        self.assertEqual(out2["state"], "COMPLETED")

    def test_test_file_changes_and_retries_force_the_review(self):
        script = {"roles": {"implementer": [sb.impl(extra_writes={"docs/t.test.txt": "x"})], "reviewer": [sb.review()]}}
        _, prompts = self.run_it(script, steps={"review": {"mode": "risk", "testGlobs": ["docs/*.test.txt"]}})
        self.assertEqual([r for r, _ in prompts], ["implementer", "reviewer"])
        retry = sb.Sandbox("ah07b-wf3-")
        self.addCleanup(retry.close)
        prompts3 = []
        script3 = {"roles": {"implementer": [sb.impl(passed=9, failed=1, outcome="PASS"), sb.impl()], "reviewer": [sb.review()]}}
        out = retry.controller(script3, prompts=prompts3).run(retry.spec(steps={"review": {"mode": "risk", "requireGlobs": ["nothing/*"]}}))
        self.assertEqual(out["state"], "COMPLETED")
        self.assertEqual([r for r, _ in prompts3], ["implementer", "implementer", "reviewer"])  # a retry always gets a review

    def test_risk_mode_needs_a_trigger_and_other_modes_refuse_triggers(self):
        base = self.box.spec()
        for review in ({"mode": "risk"}, {"mode": "always", "requireGlobs": ["x"]}, {"mode": "risk", "minChangedLines": 0}):
            with self.assertRaises(InputError, msg=str(review)):
                specmod.load_spec(dict(base, steps=dict(base["steps"], review=review)))

    def test_usage_report_adds_up_and_keeps_unknown_apart(self):
        usage = {"input": 100, "output": 50, "cacheRead": 900, "cacheWrite": 200}
        out, _ = self.run_it({"roles": {"implementer": [sb.impl(usage=usage, cost="0.01")], "reviewer": [sb.review()]}})
        self.assertEqual(out["state"], "COMPLETED")
        rep = usage_report.usage_report(self.box.events())
        self.assertEqual(rep["byStep"]["implement"]["knownTokens"], 1250)
        self.assertEqual(rep["totals"]["unknownUsageCalls"], 1)  # the reviewer reported nothing: UNKNOWN, not 0
        self.assertEqual(rep["totals"]["knownTokens"], 1250)
        self.assertEqual(rep["totals"]["cachedInputTokens"], 900)
        parts = rep["totals"]
        self.assertEqual(parts["inputTokens"] + parts["cachedInputTokens"] + parts["cacheWriteTokens"], parts["totalInputTokens"])


if __name__ == "__main__":
    unittest.main()
