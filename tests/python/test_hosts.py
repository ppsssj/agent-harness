import json
import os
import shutil
import sys
import tempfile
import threading
import time
import unittest

import builders as b
from agent_harness import evidence, jsonutil, roles
from agent_harness.hosts import base, contract as c, process, redact
from agent_harness.hosts.claude import ClaudeCodeAdapter
from agent_harness.hosts.codex import CodexAdapter
from agent_harness.hosts.fake import FakeAdapter, Scenario
from agent_harness.jsonutil import InputError

MOCK = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mock_host.py")
CLAUDE_OK = b.dumps(b.claude_result())
CODEX_OK = b.jsonl(b.codex_events())
READ_ONLY = c.ExecutionPolicy(allow_tools=("read", "search"), host_limited_ok=True)


# Invented secret look-alikes assembled at runtime, so no scanner-matching literal exists in the repository.
FAKE_ANTHROPIC = "s" + "k-" + "ant-api03-" + "abcdefghijklmnopqrstuvwx"
FAKE_GITHUB = "g" + "hp_" + "abcdefghijklmnopqrstuvwxyz0123456789"
FAKE_AWS = "AK" + "IA" + "ABCDEFGHIJKLMNOP"
FAKE_JWT = "e" + "yJ" + "hbGciOiJIUzI1NiJ9." + "e" + "yJ" + "zdWIiOiIxMjM0In0.abcdefghij"
FAKE_OPENAI = "s" + "k-" + "should-not-leak-1234567890"
FAKE_ANTHROPIC_ENV = "s" + "k-" + "ant-should-not-leak-123456"


def read_text(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(obj, handle)


def read_json(path):
    return json.loads(read_text(path))


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def pid_alive(pid):
    if os.name == "nt":
        import ctypes
        handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return code.value == 259
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ah03-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = os.path.join(self.tmp, "project")
        os.makedirs(self.project)
        with open(os.path.join(self.project, "a.txt"), "w") as handle:
            handle.write("hello")
        self.logs = os.path.join(self.tmp, "logs")
        self.n = 0

    def request(self, policy=READ_ONLY, role="reviewer", prompt="Reply with exactly: OK", timeout=30, model=None, log=True, **kw):
        self.n += 1
        return c.HostRequest(task_id="task-%d" % self.n, run_id="run-1", project_root=self.project, role=role, prompt=prompt,
                             timeout_s=timeout, policy=policy, model_preference=model, log_root=self.logs if log else None, **kw)

    def fake(self, scenario, flavor="claude", **kw):
        return FakeAdapter(scenario, flavor=flavor, **kw)

    def run_fake(self, scenario, flavor="claude", policy=READ_ONLY, **kw):
        adapter = self.fake(scenario, flavor)
        return adapter, adapter.run(self.request(policy, **kw))


class ContractTests(Base):
    def test_request_validation(self):
        good = self.request()
        c.validate_request(good)
        bad = [dict(task_id="bad id"), dict(run_id=""), dict(role="Reviewer"), dict(prompt="  "), dict(prompt="a\x00b"), dict(timeout_s=0),
               dict(timeout_s=601), dict(timeout_s=True), dict(model_preference="--dangerously-skip-permissions"), dict(model_preference="a b"),
               dict(project_root=os.path.join(self.tmp, "nope"))]
        for override in bad:
            with self.subTest(override):
                fields = dict(task_id="t", run_id="r", project_root=self.project, role="reviewer", prompt="x", timeout_s=5)
                fields.update(override)
                with self.assertRaises(InputError):
                    c.validate_request(c.HostRequest(**fields))

    def test_policy_validation(self):
        for policy in [c.ExecutionPolicy(allow_tools=("rm",)), c.ExecutionPolicy(allow_tools=("edit",)),
                       c.ExecutionPolicy(allow_tools=("read",), write_scope=("src/*",)),
                       c.ExecutionPolicy(allow_tools=("edit",), write_scope=("../x",)),
                       c.ExecutionPolicy(allow_tools=("edit",), write_scope=("/etc/*",)),
                       c.ExecutionPolicy(max_output_bytes=10), c.ExecutionPolicy(approval_id="bad id")]:
            with self.subTest(policy):
                with self.assertRaises(InputError):
                    c.validate_request(self.request(policy))

    def test_result_skeleton_defaults_are_not_success(self):
        result = c.new_result(self.request(), "x")
        self.assertEqual(result["executionStatus"], c.ERROR)
        self.assertIsNone(result["exitCode"])
        self.assertEqual(result["durationMs"]["status"], "UNKNOWN")
        self.assertEqual(result["retries"], 0)


class FakeAdapterPipelineTests(Base):
    def test_success_claude(self):
        adapter, r = self.run_fake(Scenario(stdout=CLAUDE_OK))
        self.assertEqual((r["executionStatus"], r["exitCode"], r["timedOut"]), (c.SUCCEEDED, 0, False))
        self.assertEqual(r["sessionId"], {"status": "MEASURED", "value": "synthetic-session-1"})
        self.assertEqual(r["model"]["value"], b.CLAUDE_MODEL)
        self.assertEqual(r["telemetryStatus"], "COMPLETE")
        self.assertEqual(r["telemetry"]["inputTokens"]["value"], 1200)
        self.assertEqual(r["telemetry"]["executionMode"], "unknown")  # a fake never claims subscription mode
        self.assertEqual(r["structuredResult"]["isError"], False)
        self.assertEqual(r["durationMs"], {"status": "MEASURED", "value": 5})
        self.assertTrue(os.path.exists(r["resultPath"]))
        self.assertEqual(read_json(r["resultPath"])["executionStatus"], c.SUCCEEDED)
        self.assertEqual(adapter.spawned, 1)

    def test_success_codex(self):
        _, r = self.run_fake(Scenario(stdout=CODEX_OK), flavor="codex")
        self.assertEqual(r["executionStatus"], c.SUCCEEDED)
        self.assertEqual(r["sessionId"]["value"], "synthetic-thread-1")
        self.assertEqual(r["model"]["status"], "UNKNOWN")
        self.assertEqual(r["structuredResult"]["text"], "synthetic")
        self.assertEqual(r["telemetry"]["inputTokens"]["value"], 315)

    def test_argv_has_no_prompt_and_no_forbidden_flag(self):
        for flavor in ("claude", "codex"):
            adapter, r = self.run_fake(Scenario(stdout=CLAUDE_OK if flavor == "claude" else CODEX_OK), flavor, prompt="SECRET-PROMPT-TEXT")
            self.assertNotIn("SECRET-PROMPT-TEXT", " ".join(r["argv"]))
            self.assertFalse(set(r["argv"]) & set(base.FORBIDDEN_FLAGS))

    def test_nonzero_exit_is_failed_never_success(self):
        for flavor, ok in (("claude", CLAUDE_OK), ("codex", CODEX_OK)):
            _, r = self.run_fake(Scenario(stdout=ok, exit_code=1), flavor)
            self.assertEqual(r["executionStatus"], c.FAILED, flavor)
            self.assertIn("NONZERO_EXIT", r["failureReasons"])

    def test_result_event_error_is_failed(self):
        _, r = self.run_fake(Scenario(stdout=b.dumps(b.claude_result(is_error=True))))
        self.assertEqual(r["executionStatus"], c.FAILED)
        self.assertIn("RESULT_IS_ERROR", r["failureReasons"])
        event = b.claude_result()
        del event["is_error"]
        _, r = self.run_fake(Scenario(stdout=b.dumps(event)))
        self.assertEqual(r["executionStatus"], c.FAILED)  # a missing flag is not "no error"

    def test_invalid_and_partial_output(self):
        cases = {"not json": b"hello world", "empty": b"", "no result event": b.jsonl([{"type": "system", "subtype": "init"}]),
                 "truncated tail": b.jsonl([{"type": "system"}]) + b'{"type":"result","total_cost'}
        for label, out in cases.items():
            with self.subTest(label):
                _, r = self.run_fake(Scenario(stdout=out, exit_code=0))
                self.assertEqual(r["executionStatus"], c.INVALID_OUTPUT)
                self.assertNotEqual(r["executionStatus"], c.SUCCEEDED)
        _, r = self.run_fake(Scenario(stdout=b"{oops", exit_code=0), flavor="codex")
        self.assertEqual(r["executionStatus"], c.INVALID_OUTPUT)
        _, r = self.run_fake(Scenario(stdout=b.jsonl(b.codex_events()[:2])), flavor="codex")
        self.assertEqual(r["executionStatus"], c.INVALID_OUTPUT)
        _, r = self.run_fake(Scenario(stdout=b.jsonl(b.codex_events()[:2] + [{"type": "turn.failed", "error": {"message": "x"}}])), flavor="codex")
        self.assertEqual(r["executionStatus"], c.FAILED)

    def test_timeout_cancel_and_spawn_error(self):
        _, r = self.run_fake(Scenario(timed_out=True, exit_code=None, stdout=CLAUDE_OK))
        self.assertEqual((r["executionStatus"], r["timedOut"]), (c.TIMED_OUT, True))
        _, r = self.run_fake(Scenario(cancelled=True, exit_code=None))
        self.assertEqual((r["executionStatus"], r["cancelled"]), (c.CANCELLED, True))
        _, r = self.run_fake(Scenario(spawn_error="FileNotFoundError", exit_code=None))
        self.assertEqual(r["executionStatus"], c.ERROR)

    def test_unsupported_options_do_not_spawn(self):
        adapter = self.fake(Scenario(stdout=CLAUDE_OK), supported_models=["claude-synthetic-model"])
        r = adapter.run(self.request(model="other-model"))
        self.assertEqual(r["executionStatus"], c.UNSUPPORTED)
        self.assertIn("MODEL_NOT_SUPPORTED", r["unsupported"])
        self.assertEqual(adapter.spawned, 0)
        ok = adapter.run(self.request(model="claude-synthetic-model"))
        self.assertEqual(ok["executionStatus"], c.SUCCEEDED)
        self.assertIn("claude-synthetic-model", ok["argv"])

    def test_codex_never_prompts_but_keeps_the_sandbox(self):
        adapter = self.fake(Scenario(stdout=CODEX_OK), "codex")
        argv = adapter.run(self.request(READ_ONLY))["argv"]
        self.assertEqual(argv[argv.index("--sandbox") + 1], "read-only")
        self.assertEqual(argv[argv.index("-c") + 1], "approval_policy=never")
        self.assertTrue(all(c.isalnum() or c in "-_=./:" for c in argv[argv.index("-c") + 1]))  # passes the Windows batch-shim guard
        for loosened in ("danger-full-access", "--dangerously-bypass-approvals-and-sandbox", "workspace-write"):
            self.assertNotIn(loosened, argv)

    def test_codex_refuses_tool_restriction_it_cannot_enforce(self):
        adapter = self.fake(Scenario(stdout=CODEX_OK), "codex")
        strict = c.ExecutionPolicy(allow_tools=("read", "search"))
        r = adapter.run(self.request(strict))
        self.assertEqual(r["executionStatus"], c.UNSUPPORTED)
        self.assertIn("TOOL_RESTRICTION_NOT_ENFORCEABLE", r["unsupported"])
        self.assertEqual(adapter.spawned, 0)
        self.assertEqual(adapter.run(self.request(READ_ONLY))["executionStatus"], c.SUCCEEDED)
        web = c.ExecutionPolicy(allow_tools=("read", "web"), host_limited_ok=True)
        self.assertIn("WEB_TOOL_NOT_CONTROLLABLE", adapter.run(self.request(web))["unsupported"])

    def test_auth_error_is_failure_with_reason(self):
        _, r = self.run_fake(Scenario(stdout=b"", stderr=b"Error: Not logged in. Please run /login", exit_code=1))
        self.assertEqual(r["executionStatus"], c.FAILED)
        self.assertIn("AUTH_ERROR", r["failureReasons"])

    def test_preflight_blocks_before_spawn(self):
        for reasons in (["NOT_LOGGED_IN"], ["AUTH_NOT_SUBSCRIPTION"], ["USER_HOOKS_PRESENT"]):
            with self.subTest(reasons):
                adapter = FakeAdapter(Scenario(stdout=CLAUDE_OK, preflight={"ok": False, "authMethod": None, "reasons": reasons, "version": None}), real=True)
                r = adapter.run(self.request(c.ExecutionPolicy(allow_tools=("read",), approval_id="approval-1")))
                self.assertEqual(r["executionStatus"], c.BLOCKED)
                self.assertEqual(r["failureReasons"], reasons)
                self.assertEqual(adapter.spawned, 0)

    def test_real_requires_approval_and_never_api_key(self):
        adapter = FakeAdapter(Scenario(stdout=CLAUDE_OK), real=True)
        r = adapter.run(self.request(READ_ONLY))
        self.assertEqual((r["executionStatus"], r["failureReasons"]), (c.BLOCKED, ["APPROVAL_REQUIRED"]))
        approved = c.ExecutionPolicy(allow_tools=("read",), approval_id="approval-1")
        r = adapter.run(self.request(approved))
        self.assertEqual(r["executionStatus"], c.SUCCEEDED)
        self.assertEqual(r["telemetry"]["executionMode"], "subscription-cli")  # preflight verified subscription auth
        self.assertEqual(r["approvalId"], "approval-1")
        key = c.ExecutionPolicy(allow_tools=("read",), approval_id="approval-1", allow_api_key=True)
        r = adapter.run(self.request(key))
        self.assertEqual((r["executionStatus"], r["failureReasons"]), (c.BLOCKED, ["API_KEY_EXECUTION_FORBIDDEN"]))
        self.assertEqual(adapter.spawned, 1)

    def test_telemetry_missing_stays_unknown_not_zero(self):
        event = {"type": "result", "subtype": "success", "is_error": False, "session_id": "s-1", "result": "ok"}
        _, r = self.run_fake(Scenario(stdout=b.dumps(event)))
        self.assertEqual(r["executionStatus"], c.SUCCEEDED)  # the answer is complete; usage simply was not reported
        for key in ("inputTokens", "outputTokens", "cachedInputTokens", "durationMs"):
            self.assertEqual(r["telemetry"][key]["status"], "UNKNOWN", key)
            self.assertIsNone(r["telemetry"][key]["value"])

    def test_telemetry_not_available_when_blocked(self):
        adapter = FakeAdapter(Scenario(stdout=CLAUDE_OK), real=True)
        r = adapter.run(self.request(READ_ONLY))
        self.assertEqual((r["telemetry"], r["telemetryStatus"]), (None, "NOT_RUN"))

    def test_credentials_never_reach_logs_or_result(self):
        secret_out = ('{"type":"result","is_error":false,"session_id":"s","result":"key %s and %s"}' % (FAKE_ANTHROPIC, FAKE_GITHUB)).encode()
        secret_err = b"ANTHROPIC_API_KEY=abcd1234efgh5678 Authorization: Bearer abcdefghijklmnop1234"
        _, r = self.run_fake(Scenario(stdout=secret_out, stderr=secret_err))
        for path in (r["stdoutPath"], r["stderrPath"], r["resultPath"]):
            text = read_text(path)
            for needle in (FAKE_ANTHROPIC[:12], FAKE_GITHUB[:10], "abcd1234efgh5678", "abcdefghijklmnop1234"):
                self.assertNotIn(needle, text, path)
        self.assertGreater(r["secretsRedacted"], 0)
        self.assertNotIn("sk-ant", r["structuredResult"]["text"])

    def test_read_only_role_writing_is_a_violation(self):
        adapter, r = self.run_fake(Scenario(stdout=CLAUDE_OK, writes={"evil.txt": b"x"}))
        self.assertEqual(r["executionStatus"], c.FAILED)
        self.assertIn("READ_ONLY_VIOLATION", r["failureReasons"])
        self.assertEqual(r["changedPaths"], ["evil.txt"])
        _, r = self.run_fake(Scenario(stdout=CLAUDE_OK))
        self.assertEqual(r["executionStatus"], c.SUCCEEDED)
        self.assertEqual(r["changedPaths"], [])

    def test_implementer_write_scope(self):
        policy = roles.policy_for("implementer", write_scope=("src/*",))
        _, r = self.run_fake(Scenario(stdout=CLAUDE_OK, writes={"src/a.py": b"1"}), policy=policy, role="implementer")
        self.assertEqual(r["executionStatus"], c.SUCCEEDED)
        self.assertEqual(r["changedPaths"], ["src/a.py"])
        _, r = self.run_fake(Scenario(stdout=CLAUDE_OK, writes={"src/b.py": b"1", "docs/x.md": b"2"}), policy=policy, role="implementer")
        self.assertEqual(r["executionStatus"], c.FAILED)
        self.assertIn("WRITE_OUTSIDE_SCOPE", r["failureReasons"])
        self.assertIn("docs/x.md", " ".join(r["warnings"]))

    def test_modified_existing_file_is_detected(self):
        _, r = self.run_fake(Scenario(stdout=CLAUDE_OK, writes={"a.txt": b"HELLO"}))  # same size as "hello"
        self.assertIn("READ_ONLY_VIOLATION", r["failureReasons"])
        self.assertEqual(r["changedPaths"], ["a.txt"])

    def test_tree_too_large_blocks_instead_of_skipping_the_check(self):
        original = base.SNAPSHOT_FILE_LIMIT
        base.SNAPSHOT_FILE_LIMIT = 0
        try:
            self.assertIsNone(base.snapshot_tree(self.project, limit=0))
            original_snapshot = base.snapshot_tree
            base.snapshot_tree = lambda root, limit=0: None
            adapter, r = self.run_fake(Scenario(stdout=CLAUDE_OK))
        finally:
            base.snapshot_tree = original_snapshot
            base.SNAPSHOT_FILE_LIMIT = original
        self.assertEqual((r["executionStatus"], adapter.spawned), (c.BLOCKED, 0))

    def test_duplicate_execution_is_refused(self):
        adapter = self.fake(Scenario(stdout=CLAUDE_OK))
        request = self.request()
        self.assertEqual(adapter.run(request)["executionStatus"], c.SUCCEEDED)
        second = adapter.run(request)
        self.assertEqual((second["executionStatus"], second["failureReasons"]), (c.BLOCKED, ["DUPLICATE_EXECUTION"]))
        self.assertEqual(adapter.spawned, 1)

    def test_no_automatic_retry(self):
        adapter, r = self.run_fake(Scenario(stdout=b"", exit_code=1))
        self.assertEqual((adapter.spawned, r["retries"]), (1, 0))

    def test_truncated_output_never_succeeds(self):
        adapter = self.fake(Scenario(stdout=CLAUDE_OK))
        original = adapter.execute

        def truncating(*a, **k):
            outcome = original(*a, **k)
            outcome.truncated = True
            return outcome

        adapter.execute = truncating
        self.assertEqual(adapter.run(self.request())["executionStatus"], c.INVALID_OUTPUT)


class RealProcessTests(Base):
    """The real adapters' process path, driven by a mock executable (no Claude Code, no Codex, no cost)."""

    def scenario_file(self, **spec):
        path = os.path.join(self.tmp, "scenario-%d.json" % self.n)
        self.n += 1
        spec.setdefault("record_argv", os.path.join(self.tmp, "argv-%d.json" % self.n))
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(spec, handle)
        return path, spec["record_argv"]

    def adapter(self, cls, **spec):
        path, record = self.scenario_file(**spec)
        self.record = record
        return cls(command_prefix=[sys.executable, MOCK, path], env={"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                                                                     "OPENAI_API_KEY": FAKE_OPENAI, "ANTHROPIC_API_KEY": FAKE_ANTHROPIC_ENV})

    approved = c.ExecutionPolicy(allow_tools=("read", "search"), host_limited_ok=True, approval_id="approval-1")

    def test_claude_end_to_end_with_mock(self):
        adapter = self.adapter(ClaudeCodeAdapter, stdout=CLAUDE_OK.decode())
        r = adapter.run(self.request(self.approved))
        self.assertEqual(r["executionStatus"], c.SUCCEEDED, r)
        self.assertEqual(r["authMethod"], {"status": "MEASURED", "value": "claude.ai"})
        self.assertEqual(r["telemetry"]["executionMode"], "subscription-cli")
        seen = read_json(self.record)
        self.assertEqual(seen["prompt_bytes"], len("Reply with exactly: OK"))
        self.assertNotIn("Reply with exactly", " ".join(seen["argv"]))
        self.assertIn("--tools", seen["argv"])
        self.assertEqual(seen["argv"][seen["argv"].index("--tools") + 1], "Read,Grep,Glob")
        for forbidden in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
            self.assertNotIn(forbidden, seen["env_names"])
        self.assertTrue(any(w.startswith("FORBIDDEN_ENV_NOT_PASSED_TO_CHILD") for w in r["warnings"]))
        self.assertNotIn("should-not-leak", json.dumps(r))

    def test_codex_end_to_end_with_mock(self):
        adapter = self.adapter(CodexAdapter, stdout=CODEX_OK.decode())
        r = adapter.run(self.request(self.approved))
        self.assertEqual(r["executionStatus"], c.SUCCEEDED, r)
        self.assertEqual(r["authMethod"]["value"], "chatgpt")
        seen = read_json(self.record)
        self.assertEqual(seen["argv"][-1], "-")
        self.assertIn("read-only", seen["argv"])

    def test_preflight_rejects_api_key_logins(self):
        api = json.dumps({"loggedIn": True, "authMethod": "apiKey", "apiProvider": "firstParty"})
        r = self.adapter(ClaudeCodeAdapter, stdout=CLAUDE_OK.decode(), auth_status=api).run(self.request(self.approved))
        self.assertEqual((r["executionStatus"], r["failureReasons"]), (c.BLOCKED, ["AUTH_NOT_SUBSCRIPTION"]))
        self.assertFalse(os.path.exists(self.record))  # the model process never started
        out = json.dumps({"loggedIn": False})
        r = self.adapter(ClaudeCodeAdapter, stdout=CLAUDE_OK.decode(), auth_status=out).run(self.request(self.approved))
        self.assertEqual(r["failureReasons"], ["NOT_LOGGED_IN"])
        r = self.adapter(CodexAdapter, stdout=CODEX_OK.decode(), login_status="Logged in using an API key").run(self.request(self.approved))
        self.assertEqual((r["executionStatus"], r["failureReasons"]), (c.BLOCKED, ["AUTH_NOT_SUBSCRIPTION"]))
        r = self.adapter(CodexAdapter, stdout=CODEX_OK.decode(), login_status="Not logged in", auth_exit=1).run(self.request(self.approved))
        self.assertEqual(r["failureReasons"], ["NOT_LOGGED_IN"])

    def test_timeout_kills_the_whole_process_tree(self):
        pidfile = os.path.join(self.tmp, "grandchild.pid")
        adapter = self.adapter(ClaudeCodeAdapter, stdout="partial", sleep=60, grandchild_pidfile=pidfile)
        started = time.monotonic()
        r = adapter.run(self.request(self.approved, timeout=2))
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual((r["executionStatus"], r["timedOut"]), (c.TIMED_OUT, True))
        pid = int(read_text(pidfile))
        deadline = time.monotonic() + 10
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(pid_alive(pid), "grandchild survived the timeout")

    def test_cancel_kills_the_whole_process_tree(self):
        pidfile = os.path.join(self.tmp, "grandchild2.pid")
        adapter = self.adapter(CodexAdapter, sleep=60, grandchild_pidfile=pidfile)
        cancel = threading.Event()
        threading.Timer(1.5, cancel.set).start()
        r = adapter.run(self.request(self.approved, timeout=60), cancel_event=cancel)
        self.assertEqual((r["executionStatus"], r["cancelled"]), (c.CANCELLED, True))
        pid = int(read_text(pidfile))
        deadline = time.monotonic() + 10
        while pid_alive(pid) and time.monotonic() < deadline:
            time.sleep(0.2)
        self.assertFalse(pid_alive(pid), "grandchild survived cancellation")

    def test_nonzero_exit_and_stderr_logged_redacted(self):
        adapter = self.adapter(ClaudeCodeAdapter, stdout="", stderr="token=abcdefgh12345678 Not logged in", exit=3)
        r = adapter.run(self.request(self.approved))
        self.assertEqual((r["executionStatus"], r["exitCode"]), (c.FAILED, 3))
        self.assertIn("AUTH_ERROR", r["failureReasons"])
        self.assertNotIn("abcdefgh12345678", read_text(r["stderrPath"]))

    def test_output_limit_marks_truncation_and_never_succeeds(self):
        adapter = self.adapter(ClaudeCodeAdapter, stdout=CLAUDE_OK.decode(), stdout_repeat=3000)
        policy = c.ExecutionPolicy(allow_tools=("read", "search"), host_limited_ok=True, approval_id="approval-1", max_output_bytes=100_000)
        r = adapter.run(self.request(policy))
        self.assertTrue(r["outputTruncated"])
        self.assertNotEqual(r["executionStatus"], c.SUCCEEDED)
        self.assertLessEqual(os.path.getsize(r["stdoutPath"]), 100_000 + 200)

    def test_missing_executable_is_error_not_success(self):
        adapter = ClaudeCodeAdapter(command_prefix=[os.path.join(self.tmp, "no-such-binary")], env={})
        r = adapter.run(self.request(self.approved))
        self.assertIn(r["executionStatus"], (c.BLOCKED, c.ERROR))
        self.assertNotEqual(r["executionStatus"], c.SUCCEEDED)

    def test_user_hooks_block_unless_accepted(self):
        cfg = os.path.join(self.tmp, "claude-config")
        os.makedirs(cfg)
        with open(os.path.join(cfg, "settings.json"), "w") as handle:
            json.dump({"hooks": {"PreToolUse": []}}, handle)
        path, _ = self.scenario_file(stdout=CLAUDE_OK.decode())
        adapter = ClaudeCodeAdapter(command_prefix=[sys.executable, MOCK, path],
                                    env={"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""), "CLAUDE_CONFIG_DIR": cfg})
        r = adapter.run(self.request(self.approved))
        self.assertEqual((r["executionStatus"], r["failureReasons"]), (c.BLOCKED, ["USER_HOOKS_PRESENT"]))
        accepted = c.ExecutionPolicy(allow_tools=("read",), approval_id="approval-1", accept_user_extensions=True)
        self.assertEqual(adapter.run(self.request(accepted))["executionStatus"], c.SUCCEEDED)


class ProcessHelperTests(unittest.TestCase):
    def test_child_env_excludes_credentials(self):
        parent = {"PATH": "p", "HOME": "h", "OPENAI_API_KEY": "x", "ANTHROPIC_API_KEY": "y", "GITHUB_TOKEN": "z", "RANDOM_VAR": "q", "CODEX_HOME": "c"}
        env, forbidden = process.build_child_env(parent)
        self.assertEqual(sorted(env), ["CODEX_HOME", "HOME", "PATH"])
        self.assertEqual(forbidden, ["ANTHROPIC_API_KEY", "GITHUB_TOKEN", "OPENAI_API_KEY"])
        self.assertNotIn("x", env.values())

    def test_batch_shim_safety(self):
        self.assertTrue(process.argv_is_batch_safe(["exec", "--json", "-C", "C:/work/dir with space", "-"]))
        for bad in ('a&b', "a|b", "a>b", "%PATH%", 'a"b', "a^b", "a;b", "a\nb", "a!b"):
            self.assertFalse(process.argv_is_batch_safe(["x", bad]), bad)

    @unittest.skipUnless(os.name == "nt", "npm .cmd shims exist on Windows")
    def test_batch_shim_with_unsafe_argument_is_blocked_before_spawn(self):
        tmp = tempfile.mkdtemp(prefix="ah03-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        shim = os.path.join(tmp, "fake.cmd")
        with open(shim, "w", encoding="ascii", newline="") as handle:
            handle.write("@echo off\r\n")
        project = os.path.join(tmp, "p&q")
        os.makedirs(project)
        adapter = CodexAdapter(command_prefix=[shim], env={})
        request = c.HostRequest("t", "r", project, "reviewer", "x", 5, c.ExecutionPolicy(allow_tools=("read",), host_limited_ok=True, approval_id="a-1"), log_root=None)
        r = adapter.run(request)
        self.assertEqual((r["executionStatus"], r["failureReasons"]), (c.BLOCKED, ["UNSAFE_CHARACTERS_FOR_BATCH_SHIM"]))

    def test_redaction_patterns(self):
        for text in ("s" + "k-abcdefghijklmnopqrstuv", "Bearer abcdefghijklmnop", FAKE_GITHUB, FAKE_AWS,
                     "password=hunter2hunter2", '"api_key": "abcdef123456"', FAKE_JWT):
            with self.subTest(text):
                self.assertTrue(redact.contains_secret(text))
                self.assertNotIn(text.split("=")[-1].strip('"'), redact.redact_text(text)[0] or "x") if "=" in text else None
        for text in ('{"input_tokens": 1200, "cache_read_input_tokens": 20000}', "total_cost_usd 0.0123", "session_id abc", "tokens: 5"):
            with self.subTest(text):
                self.assertFalse(redact.contains_secret(text), text)


class RoleAndCompletionTests(Base):
    def test_roles_file_is_valid_and_complete(self):
        loaded = roles.load_roles()
        self.assertEqual(sorted(loaded), ["implementer", "planner", "reporter", "reviewer", "verifier"])
        for name, role in loaded.items():
            self.assertTrue(role["enforcement"], name)
            if role["usesHost"] and name != "implementer":
                self.assertEqual(role["writeScope"] if name in ("planner", "reviewer") else [], [], name)

    def test_policy_mapping(self):
        reviewer = roles.policy_for("reviewer")
        self.assertEqual((reviewer.allow_tools, reviewer.write_scope), (("read", "search"), ()))
        with self.assertRaises(InputError):
            roles.policy_for("implementer")  # no explicit scope
        with self.assertRaises(InputError):
            roles.policy_for("reviewer", write_scope=("src/*",))
        with self.assertRaises(InputError):
            roles.policy_for("reviewer", extra_tools=("shell",))
        with self.assertRaises(InputError):
            roles.policy_for("verifier")  # no host
        with self.assertRaises(InputError):
            roles.policy_for("ghost")
        impl = roles.policy_for("implementer", write_scope=("src/*",))
        self.assertNotIn("shell", impl.allow_tools)
        self.assertIn("shell", roles.policy_for("implementer", write_scope=("src/*",), extra_tools=("shell",)).allow_tools)

    def test_reviewer_prompt_excludes_implementer_claims(self):
        prompt = roles.build_reviewer_prompt("Add feature X", ["src/a.py"], "status: FAILED")
        self.assertIn("status: FAILED", prompt)
        self.assertIn("independent reviewer", prompt)
        with self.assertRaises(InputError):
            roles.build_reviewer_prompt("Add feature X", [], "s", implementer_claims="all tests pass")
        with self.assertRaises(InputError):
            roles.build_reviewer_prompt("  ", [], "s")

    def test_codex_implementer_without_shell_is_unsupported_not_silently_widened(self):
        adapter = self.fake(Scenario(stdout=CODEX_OK), "codex")
        policy = roles.policy_for("implementer", write_scope=("src/*",))
        r = adapter.run(self.request(policy, role="implementer"))
        self.assertEqual(r["executionStatus"], c.UNSUPPORTED)
        full = roles.policy_for("implementer", write_scope=("src/*",), extra_tools=("shell",))
        self.assertEqual(adapter.run(self.request(full, role="implementer"))["executionStatus"], c.SUCCEEDED)

    def verified(self):
        case = b.good_case(os.path.join(self.tmp, "case"))
        path = case.save()
        bundle = jsonutil.loads(read_bytes(path))
        evidence.validate_bundle(bundle)
        return evidence.verify(bundle, case.root, evidence.load_policy(None), b.RUN, b.COMMIT)

    def test_completion_requires_verified_result(self):
        ok = self.verified()
        self.assertEqual(ok["status"], "VERIFIED")
        done = roles.decide_completion(ok, b.RUN, "NO_BLOCKING_FINDINGS")
        self.assertEqual(done, {"state": "COMPLETE", "reasons": []})

    def test_verifier_failure_blocks_completion_despite_approvals(self):
        case = b.good_case(os.path.join(self.tmp, "bad"), passed=9, failed=1)
        path = case.save()
        bundle = jsonutil.loads(read_bytes(path))
        evidence.validate_bundle(bundle)
        failed = evidence.verify(bundle, case.root, evidence.load_policy(None), b.RUN, b.COMMIT)
        self.assertEqual(failed["status"], "FAILED")
        success_host = {"role": "implementer", "executionStatus": c.SUCCEEDED, "policyViolations": []}
        result = roles.decide_completion(failed, b.RUN, "NO_BLOCKING_FINDINGS", host_results=[success_host])
        self.assertEqual(result["state"], "NOT_COMPLETE")
        self.assertIn("VERIFIER_FAILED", result["reasons"])

    def test_completion_gate_cases(self):
        ok = self.verified()
        cases = {
            "missing result": (None, b.RUN, "NO_BLOCKING_FINDINGS", "VERIFIER_RESULT_MISSING"),
            "other run": (ok, "run-other", "NO_BLOCKING_FINDINGS", "VERIFIER_RESULT_RUN_MISMATCH"),
            "blocking review": (ok, b.RUN, "BLOCKING_FINDINGS", "REVIEW_BLOCKING_FINDINGS"),
            "unable to review": (ok, b.RUN, "UNABLE_TO_REVIEW", "REVIEW_UNABLE_TO_REVIEW"),
            "invalid verdict": (ok, b.RUN, "LGTM", "REVIEW_VERDICT_INVALID"),
            "no review": (ok, b.RUN, None, "REVIEW_MISSING"),
            "wrong schema": (dict(ok, schemaVersion="x"), b.RUN, "NO_BLOCKING_FINDINGS", "VERIFIER_RESULT_WRONG_SCHEMA"),
            "forged status": (dict(ok, status="VERIFIED", exitCode=1), b.RUN, "NO_BLOCKING_FINDINGS", "VERIFIER_VERIFIED"),
            "insufficient": (dict(ok, status="INSUFFICIENT_EVIDENCE", exitCode=3), b.RUN, "NO_BLOCKING_FINDINGS", "VERIFIER_INSUFFICIENT_EVIDENCE"),
        }
        for label, (verification, run_id, verdict, reason) in cases.items():
            with self.subTest(label):
                result = roles.decide_completion(verification, run_id, verdict)
                self.assertEqual(result["state"], "NOT_COMPLETE")
                self.assertIn(reason, result["reasons"])
        self.assertEqual(roles.decide_completion(ok, b.RUN, None, require_review=False)["state"], "COMPLETE")
        bad_host = {"role": "implementer", "executionStatus": c.FAILED, "policyViolations": ["WRITE_OUTSIDE_SCOPE"]}
        result = roles.decide_completion(ok, b.RUN, "NO_BLOCKING_FINDINGS", host_results=[bad_host])
        self.assertEqual(result["state"], "NOT_COMPLETE")
        self.assertIn("HOST_POLICY_VIOLATION:implementer", result["reasons"])


class HostCliTests(Base):
    def cli(self, *args, env=None):
        import subprocess
        e = dict(os.environ)
        e.pop("AH_ALLOW_REAL_HOST_EXECUTION", None)
        e.update(env or {})
        done = subprocess.run([sys.executable, "-I", os.path.join(os.path.abspath(b.TOOLS), "ah.py"), *args], capture_output=True, text=True, encoding="utf-8", env=e)
        return done.returncode, done.stdout, done.stderr

    def test_real_host_run_is_blocked_without_the_explicit_switch(self):
        for host in ("claude", "codex"):
            code, out, err = self.cli("host", "run", "--host", host, "--isolated-temp", "--no-tools", "--prompt", "x", "--approval-id", "approval-1")
            self.assertEqual(code, 5, (host, out, err))
            self.assertIn("BLOCKED", err)

    def test_fake_host_run_and_plan(self):
        scenario = os.path.join(self.tmp, "s.json")
        write_json(scenario, {"stdout": CLAUDE_OK.decode(), "exitCode": 0})
        code, out, err = self.cli("host", "run", "--host", "fake", "--scenario", scenario, "--project-root", self.project, "--prompt", "x",
                                  "--log-root", self.logs, "--report", "json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["executionStatus"], "SUCCEEDED")
        write_json(scenario, {"stdout": "", "exitCode": 1})
        code, out, _ = self.cli("host", "run", "--host", "fake", "--scenario", scenario, "--project-root", self.project, "--prompt", "x",
                                "--task-id", "task-2", "--log-root", self.logs)
        self.assertEqual(code, 1)
        code, out, _ = self.cli("host", "plan", "--host", "claude", "--isolated-temp", "--no-tools", "--prompt", "x")
        self.assertEqual(code, 0)
        plan = json.loads(out)
        self.assertEqual(plan["promptDelivery"], "stdin (never in argv)")
        self.assertEqual(plan["retries"], 0)
        self.assertNotIn("-p x", " ".join(plan["argvTail"]))
        code, _, _ = self.cli("host", "plan", "--host", "codex", "--role", "implementer", "--write-scope", "src/*", "--project-root", self.project, "--prompt", "x")
        self.assertEqual(code, 6)  # Codex cannot enforce the implementer's tool list

    def test_input_errors_exit_2(self):
        self.assertEqual(self.cli("host", "run", "--host", "fake", "--prompt", "x")[0], 2)
        self.assertEqual(self.cli("host", "run", "--host", "fake", "--isolated-temp", "--role", "nobody", "--prompt", "x")[0], 2)

    def test_completion_cli(self):
        ok = self.verified()
        path = os.path.join(self.tmp, "v.json")
        write_json(path, ok)
        self.assertEqual(self.cli("completion", "--verification", path, "--expect-run-id", b.RUN, "--review-verdict", "NO_BLOCKING_FINDINGS")[0], 0)
        self.assertEqual(self.cli("completion", "--verification", path, "--expect-run-id", b.RUN)[0], 1)
        self.assertEqual(self.cli("completion", "--verification", os.path.join(self.tmp, "none.json"), "--expect-run-id", b.RUN)[0], 2)

    def verified(self):
        case = b.good_case(os.path.join(self.tmp, "case2"))
        bundle = jsonutil.loads(read_bytes(case.save()))
        evidence.validate_bundle(bundle)
        return evidence.verify(bundle, case.root, evidence.load_policy(None), b.RUN, b.COMMIT)


if __name__ == "__main__":
    unittest.main()
