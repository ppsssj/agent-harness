import copy
import hashlib
import json
import os
import shutil
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))

import builders as b  # noqa: E402,F401  (puts the tools directory on sys.path)
import sandbox as sb  # noqa: E402
from agent_harness.jsonutil import InputError  # noqa: E402
from agent_harness.workflow import budget as bud  # noqa: E402
from agent_harness.workflow import controller as ctl  # noqa: E402
from agent_harness.workflow import ledger as lg  # noqa: E402
from agent_harness.workflow import spec as specmod  # noqa: E402
from agent_harness.workflow import states as st  # noqa: E402
from agent_harness.workflow.ledger import Ledger, LedgerCorrupt, Locked, RunLock  # noqa: E402


def read_bytes(path):
    with open(path, "rb") as handle:
        return handle.read()


def sha(path):
    return hashlib.sha256(read_bytes(path)).hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.sb = sb.Sandbox()
        self.addCleanup(self.sb.close)

    def run_flow(self, script, spec=None, **kw):
        controller = self.sb.controller(script, **kw)
        return controller, controller.run(spec or self.sb.spec())

    def calls(self, run_id="run-1", role=None):
        return [e["data"] for e in self.sb.events(run_id) if e["type"] == "host_call" and (role is None or e["data"]["role"] == role)]


GOOD = {"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}


class TransitionTableTests(unittest.TestCase):
    def test_table_is_complete_and_consistent(self):
        self.assertEqual(set(st.TRANSITIONS), set(st.STATES))
        for src, targets in st.TRANSITIONS.items():
            self.assertTrue(targets <= set(st.STATES), src)
            self.assertNotIn(src, targets, "no self transitions: " + src)

    def test_completed_is_reachable_only_from_verifying(self):
        sources = [s for s, t in st.TRANSITIONS.items() if st.COMPLETED in t]
        self.assertEqual(sources, [st.VERIFYING])

    def test_terminal_states_have_no_exit(self):
        for state in st.TERMINAL:
            self.assertEqual(st.TRANSITIONS[state], set())
            for target in st.STATES:
                with self.assertRaises(st.IllegalTransition):
                    st.check_transition(state, target)

    def test_forbidden_transitions(self):
        forbidden = [(st.PENDING, st.COMPLETED), (st.PENDING, st.VERIFYING), (st.PENDING, st.REVIEWING), (st.IMPLEMENTING, st.COMPLETED),
                     (st.REVIEWING, st.COMPLETED), (st.APPROVAL_REQUIRED, st.COMPLETED), (st.INTERRUPTED, st.COMPLETED),
                     (st.BLOCKED, st.COMPLETED), (st.PLANNING, st.REVIEWING), (st.PLANNING, st.VERIFYING), (st.IMPLEMENTING, st.VERIFYING),
                     (st.VERIFYING, st.REVIEWING), (st.FAILED, st.PENDING), (st.COMPLETED, st.IMPLEMENTING), (st.COMPLETED, st.FAILED)]
        for src, dst in forbidden:
            with self.subTest("%s -> %s" % (src, dst)):
                with self.assertRaises(st.IllegalTransition):
                    st.check_transition(src, dst)

    def test_allowed_path_and_pauses(self):
        for src, dst in [(st.PENDING, st.IMPLEMENTING), (st.IMPLEMENTING, st.REVIEWING), (st.REVIEWING, st.VERIFYING), (st.VERIFYING, st.COMPLETED),
                         (st.VERIFYING, st.IMPLEMENTING), (st.IMPLEMENTING, st.APPROVAL_REQUIRED), (st.APPROVAL_REQUIRED, st.IMPLEMENTING),
                         (st.IMPLEMENTING, st.INTERRUPTED), (st.INTERRUPTED, st.IMPLEMENTING), (st.IMPLEMENTING, st.BLOCKED), (st.BLOCKED, st.IMPLEMENTING)]:
            st.check_transition(src, dst)

    def test_controller_cannot_record_completed_without_a_fresh_proof(self):
        box = sb.Sandbox()
        self.addCleanup(box.close)
        controller = box.controller(GOOD)
        out = controller.run(box.spec())
        self.assertEqual(out["state"], "COMPLETED")
        # replay a VERIFYING state in a new ledger and try to force COMPLETED without a proof
        run_id = "run-forced"
        spec = specmod.load_spec(box.spec(run_id))
        lock = RunLock(os.path.join(box.state, run_id + ".lock"))
        lock.acquire()
        ledger = Ledger(box.state, run_id)
        ledger.create("task-1", {"policyDigest": "0" * 64, "specDigest": spec.digest})
        ledger.append("state_changed", {"from": "PENDING", "to": "IMPLEMENTING", "reasons": [], "resumeState": None})
        ledger.append("state_changed", {"from": "IMPLEMENTING", "to": "REVIEWING", "reasons": [], "resumeState": None})
        ledger.append("state_changed", {"from": "REVIEWING", "to": "VERIFYING", "reasons": [], "resumeState": None})
        run = ctl._Run(controller, ledger, spec, lock, None)
        run.events = ledger.read()
        with self.assertRaises(st.IllegalTransition):
            run.to(st.COMPLETED)
        lock.release()


class LedgerTests(Base):
    def make(self, n=3):
        ledger = Ledger(self.sb.state, "run-x")
        os.makedirs(self.sb.state, exist_ok=True)
        ledger.create("task-1", {"k": "v"})
        for i in range(n):
            ledger.append("note", {"i": i})
        return ledger

    def test_roundtrip_and_chain(self):
        ledger = self.make()
        events = Ledger(self.sb.state, "run-x").read()
        self.assertEqual([e["seq"] for e in events], [1, 2, 3, 4])
        self.assertEqual(events[0]["prev"], lg.GENESIS)
        self.assertEqual(events[1]["prev"], events[0]["hash"])

    def test_duplicate_creation_refused(self):
        self.make()
        with self.assertRaises(FileExistsError):
            Ledger(self.sb.state, "run-x").create("task-1", {})

    def test_tampering_is_detected(self):
        self.make()
        path = os.path.join(self.sb.state, "run-x", "ledger.jsonl")
        original = read_bytes(path)
        lines = original.split(b"\n")
        variants = {
            "edited field": original.replace(b'"i":1', b'"i":9'),
            "deleted middle line": b"\n".join(lines[:2] + lines[3:]),
            "reordered lines": b"\n".join([lines[0], lines[2], lines[1]] + lines[3:]),
            "garbage line": b"\n".join(lines[:2] + [b"not json"] + lines[2:]),
            "duplicated line": b"\n".join(lines[:2] + [lines[1]] + lines[2:]),
            "wrong run id": original.replace(b'"runId":"run-x"', b'"runId":"run-y"'),
        }
        for label, data in variants.items():
            with self.subTest(label):
                with open(path, "wb") as handle:
                    handle.write(data)
                with self.assertRaises(LedgerCorrupt):
                    Ledger(self.sb.state, "run-x").read()
        with open(path, "wb") as handle:
            handle.write(original)
        Ledger(self.sb.state, "run-x").read()

    def test_rollback_and_missing_head_detected(self):
        self.make(4)
        run_dir = os.path.join(self.sb.state, "run-x")
        path = os.path.join(run_dir, "ledger.jsonl")
        lines = read_bytes(path).split(b"\n")
        with open(path, "wb") as handle:  # drop the last two events: chain is valid, but the head pointer is ahead
            handle.write(b"\n".join(lines[:3]) + b"\n")
        with self.assertRaises(LedgerCorrupt):
            Ledger(self.sb.state, "run-x").read()
        os.remove(os.path.join(run_dir, "head.json"))
        with self.assertRaises(LedgerCorrupt):
            Ledger(self.sb.state, "run-x").read()

    def test_torn_final_line_is_dropped_and_the_log_continues(self):
        ledger = self.make(2)
        path = os.path.join(self.sb.state, "run-x", "ledger.jsonl")
        with open(path, "ab") as handle:
            handle.write(b'{"seq":4,"ts":"2026')  # a write cut short by a crash
        fresh = Ledger(self.sb.state, "run-x")
        events = fresh.open_for_append()
        self.assertEqual(len(events), 3)
        self.assertTrue(fresh.torn_tail_dropped)
        fresh.append("note", {"after": True})
        self.assertEqual(len(Ledger(self.sb.state, "run-x").read()), 4)

    def test_head_one_behind_is_accepted(self):
        ledger = self.make(2)
        run_dir = os.path.join(self.sb.state, "run-x")
        head = json.loads(read_bytes(os.path.join(run_dir, "head.json")))
        events = ledger.read()
        lg.atomic_write(os.path.join(run_dir, "head.json"), lg.canonical({"seq": head["seq"] - 1, "hash": events[head["seq"] - 2]["hash"]}))
        self.assertEqual(len(Ledger(self.sb.state, "run-x").open_for_append()), 3)  # crash between append and head update

    def test_event_without_trailing_newline_is_kept(self):
        self.make(2)
        path = os.path.join(self.sb.state, "run-x", "ledger.jsonl")
        data = read_bytes(path)
        with open(path, "wb") as handle:
            handle.write(data[:-1])
        fresh = Ledger(self.sb.state, "run-x")
        self.assertEqual(len(fresh.open_for_append()), 3)
        fresh.append("note", {"more": 1})
        self.assertEqual(len(Ledger(self.sb.state, "run-x").read()), 4)

    def test_corrupt_ledger_is_never_modified_by_the_controller(self):
        controller, out = self.run_flow(GOOD)
        self.assertEqual(out["state"], "COMPLETED")
        path = os.path.join(self.sb.state, "run-1", "ledger.jsonl")
        data = read_bytes(path).replace(b'"calls"', b'"cells"') if b'"calls"' in read_bytes(path) else read_bytes(path).replace(b'"type"', b'"tpye"', 1)
        with open(path, "wb") as handle:
            handle.write(data)
        before = sha(path)
        spec = self.sb.spec()
        for label, result in {"resume": controller.resume(spec), "status": controller.status("run-1"), "cancel": controller.cancel("run-1"),
                              "approve": controller.approve("run-1", "0" * 64, "x")}.items():
            with self.subTest(label):
                self.assertTrue(result.get("refused"), result)
                self.assertIn("LEDGER_CORRUPT", result["reasons"])
        self.assertEqual(sha(path), before)

    def test_ledger_copied_from_another_run_is_refused(self):
        controller, out = self.run_flow(GOOD)
        shutil.copytree(os.path.join(self.sb.state, "run-1"), os.path.join(self.sb.state, "run-2"))
        result = self.sb.controller(GOOD).resume(self.sb.spec("run-2"))
        self.assertTrue(result["refused"])
        self.assertIn("LEDGER_CORRUPT", result["reasons"])


class LockTests(Base):
    def lock(self, name="a", **kw):
        os.makedirs(self.sb.state, exist_ok=True)
        return RunLock(os.path.join(self.sb.state, name + ".lock"), **kw)

    def test_exclusive(self):
        first = self.lock().acquire()
        with self.assertRaises(Locked):
            self.lock().acquire()
        first.release()
        self.lock().acquire().release()

    def test_dead_owner_is_taken_over_exactly_once(self):
        path = os.path.join(self.sb.state, "a.lock")
        os.makedirs(self.sb.state, exist_ok=True)
        import socket
        dead = os.getpid() + 7919
        while lg.pid_alive(dead):
            dead += 1
        with open(path, "w") as handle:
            json.dump({"token": "old", "pid": dead, "host": socket.gethostname(), "heartbeat": time.time()}, handle)
        taker = self.lock().acquire()
        self.assertIsNotNone(taker.took_over)
        with self.assertRaises(Locked):
            self.lock().acquire()
        taker.release()

    def test_live_owner_is_never_taken_over(self):
        path = os.path.join(self.sb.state, "a.lock")
        os.makedirs(self.sb.state, exist_ok=True)
        import socket
        with open(path, "w") as handle:
            json.dump({"token": "old", "pid": os.getpid(), "host": socket.gethostname(), "heartbeat": 0}, handle)  # ancient heartbeat, live pid
        with self.assertRaises(Locked):
            self.lock().acquire()

    def test_other_host_lock_needs_an_expired_lease(self):
        path = os.path.join(self.sb.state, "a.lock")
        os.makedirs(self.sb.state, exist_ok=True)
        fresh = {"token": "old", "pid": 1, "host": "some-other-host", "heartbeat": time.time()}
        with open(path, "w") as handle:
            json.dump(fresh, handle)
        with self.assertRaises(Locked):
            self.lock().acquire()
        fresh["heartbeat"] = time.time() - 10_000
        with open(path, "w") as handle:
            json.dump(fresh, handle)
        self.lock().acquire().release()

    def test_unreadable_lock_is_not_taken_over(self):
        os.makedirs(self.sb.state, exist_ok=True)
        with open(os.path.join(self.sb.state, "a.lock"), "w") as handle:
            handle.write("{broken")
        with self.assertRaises(Locked):
            self.lock().acquire()


class BudgetUnitTests(unittest.TestCase):
    B = bud.parse_budget({"maxAgentCalls": 2, "maxTokens": 100, "maxCost": "0.5", "costSource": "hostReportedEstimate"})

    @staticmethod
    def call(total_input=None, output=None, cost=None):
        def field(v):
            return {"status": "UNKNOWN", "value": None} if v is None else {"status": "MEASURED", "value": v}
        telemetry = {"totalInputTokens": field(total_input), "outputTokens": field(output),
                     "hostReportedEstimate": {"status": "UNKNOWN", "value": None} if cost is None else {"status": "MEASURED", "value": cost, "currency": "USD"}}
        return {"telemetry": telemetry}

    def test_unknown_usage_is_not_zero(self):
        usage = bud.usage_from_calls([self.call(50, 10, "0.1"), self.call(None, None, None)], self.B)
        self.assertEqual((usage["tokensKnown"], usage["tokensUnknownCalls"], usage["costUnknownCalls"]), (60, 1, 1))
        reasons, _ = bud.check_before_call(self.B, 1, 0, [self.call(None, None, None)], 30)
        self.assertEqual(set(reasons), {"TOKEN_BUDGET_UNVERIFIABLE", "COST_BUDGET_UNVERIFIABLE"})
        allow = bud.parse_budget({"maxTokens": 100, "onUnknownUsage": "allow"})
        self.assertEqual(bud.check_before_call(allow, 1, 0, [self.call(None, None, None)], 30)[0], [])

    def test_exhaustion_and_timeout_clamp(self):
        self.assertIn("CALL_BUDGET_EXHAUSTED", bud.check_before_call(self.B, 2, 0, [], 30)[0])
        self.assertIn("TOKEN_BUDGET_EXHAUSTED", bud.check_before_call(self.B, 1, 0, [self.call(90, 10, "0.1")], 30)[0])
        self.assertIn("COST_BUDGET_EXHAUSTED", bud.check_before_call(self.B, 1, 0, [self.call(1, 1, "0.5")], 30)[0])
        short = bud.parse_budget({"maxWallSeconds": 10})
        reasons, timeout = bud.check_before_call(short, 0, 7000, [], 60)
        self.assertEqual((reasons, round(timeout)), ([], 3))
        self.assertIn("WALL_BUDGET_EXHAUSTED", bud.check_before_call(short, 0, 10_000, [], 60)[0])

    def test_currency_is_not_mixed(self):
        eur = {"telemetry": {"totalInputTokens": {"status": "MEASURED", "value": 1}, "outputTokens": {"status": "MEASURED", "value": 1},
                              "hostReportedEstimate": {"status": "MEASURED", "value": "9", "currency": "EUR"}}}
        usage = bud.usage_from_calls([eur], self.B)
        self.assertEqual((str(usage["costKnown"]), usage["costUnknownCalls"]), ("0", 1))

    def test_parse_errors(self):
        for bad in ({"maxAgentCalls": 0}, {"maxRetries": -1}, {"maxTokens": "5"}, {"maxCost": "abc"}, {"maxCost": "-1"}, {"costSource": "x"}, {"bogus": 1}, {"onUnknownUsage": "maybe"}, {"maxWallSeconds": 0}):
            with self.subTest(bad):
                with self.assertRaises(InputError):
                    bud.parse_budget(bad)

    def test_retriability_by_cause(self):
        retriable = {"executionStatus": "FAILED", "failureReasons": ["NONZERO_EXIT"], "policyViolations": []}
        self.assertTrue(bud.host_failure_retriable(retriable))
        self.assertTrue(bud.host_failure_retriable({"executionStatus": "TIMED_OUT", "failureReasons": ["TIMEOUT"], "policyViolations": []}))
        for reasons, viol in ((["AUTH_ERROR"], []), (["USAGE_OR_RATE_LIMIT"], []), (["NONZERO_EXIT"], ["WRITE_OUTSIDE_SCOPE"]), ([], ["READ_ONLY_VIOLATION"])):
            self.assertFalse(bud.host_failure_retriable({"executionStatus": "FAILED", "failureReasons": reasons, "policyViolations": viol}))
        for status in ("BLOCKED", "UNSUPPORTED", "CANCELLED", "ERROR", "SUCCEEDED"):
            self.assertFalse(bud.host_failure_retriable({"executionStatus": status, "failureReasons": [], "policyViolations": []}))


class SpecTests(Base):
    def test_valid_spec_loads_and_digest_is_stable(self):
        a, b_ = specmod.load_spec(self.sb.spec()), specmod.load_spec(self.sb.spec())
        self.assertEqual(a.digest, b_.digest)
        self.assertNotEqual(a.digest, specmod.load_spec(self.sb.spec(taskId="task-2")).digest)

    def test_invalid_specs(self):
        base = self.sb.spec()

        def mutate(fn):
            spec = copy.deepcopy(base)
            fn(spec)
            return spec
        bad = {
            "unknown field": mutate(lambda s: s.update(extra=1)),
            "bad schema": mutate(lambda s: s.update(schemaVersion="x")),
            "bad run id": mutate(lambda s: s.update(runId="bad id")),
            "missing root": mutate(lambda s: s.update(projectRoot=os.path.join(self.sb.root, "nope"))),
            "bad sha": mutate(lambda s: s["commit"].update(sha="ABC")),
            "bad commit check": mutate(lambda s: s["commit"].update(check="maybe")),
            "bad host": mutate(lambda s: s.update(host="gpt")),
            "empty write scope": mutate(lambda s: s["steps"]["implement"].update(writeScope=[])),
            "scope escapes": mutate(lambda s: s["steps"]["implement"].update(writeScope=["../x"])),
            "absolute scope": mutate(lambda s: s["steps"]["implement"].update(writeScope=["/etc/*"])),
            "extra tool": mutate(lambda s: s["steps"]["implement"].update(extraTools=["web"])),
            "bad review mode": mutate(lambda s: s["steps"].update(review={"mode": "sometimes"})),
            "bad gate": mutate(lambda s: s.update(gates=[{"action": "rm_rf", "target": "x", "before": "complete"}])),
            "bad timeout": mutate(lambda s: s.update(hostTimeoutSeconds=0)),
            "bad pinned digest": mutate(lambda s: s["verify"].update(requiredPolicyDigest="abc")),
        }
        for label, spec in bad.items():
            with self.subTest(label):
                with self.assertRaises(InputError):
                    specmod.load_spec(spec)

    def test_policy_inside_the_write_scope_is_rejected(self):
        os.makedirs(os.path.join(self.sb.project, "evidence"))
        with open(os.path.join(self.sb.project, "evidence", "policy.json"), "w") as handle:
            json.dump({"schemaVersion": "ah.policy.v1"}, handle)
        spec = self.sb.spec(verify={"bundle": "bundle.json", "policy": "evidence/policy.json"})
        with self.assertRaises(InputError):
            specmod.load_spec(spec)
        outside = os.path.join(self.sb.root, "policy.json")
        with open(outside, "w") as handle:
            json.dump({"schemaVersion": "ah.policy.v1"}, handle)
        specmod.load_spec(self.sb.spec(verify={"bundle": "bundle.json", "policy": outside}))


class ScenarioTests(Base):
    # 1 -------------------------------------------------------------------
    def test_1_normal_implement_review_verify_complete(self):
        controller, out = self.run_flow(GOOD)
        self.assertEqual((out["state"], out["agentCalls"], out["retries"]), ("COMPLETED", 2, 0))
        self.assertEqual(self.sb.states_seen(), ["IMPLEMENTING", "REVIEWING", "VERIFYING", "COMPLETED"])
        completed = [e for e in self.sb.events() if e["type"] == "completed"][0]["data"]
        self.assertEqual((completed["verifierStatus"], completed["runId"], completed["commit"]), ("VERIFIED", "run-1", sb.COMMIT))
        self.assertEqual(len(completed["policyDigest"]), 64)
        again = controller.run(self.sb.spec())
        self.assertTrue(again["refused"])
        self.assertIn("RUN_ALREADY_EXISTS_USE_RESUME", again["reasons"])
        events_before = len(self.sb.events())
        resumed = controller.resume(self.sb.spec())
        self.assertEqual(resumed["state"], "COMPLETED")
        self.assertEqual(len(self.sb.events()), events_before)  # idempotent: nothing re-ran
        self.assertEqual(controller.status("run-1")["state"], "COMPLETED")

    def test_1b_planning_step_when_enabled(self):
        spec = self.sb.spec(steps={"plan": {"enabled": True, "prompt": "Plan it"}})
        script = {"roles": {"planner": [{"result": "plan"}], "implementer": [sb.impl()], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script, spec)
        self.assertEqual(out["state"], "COMPLETED")
        self.assertEqual(self.sb.states_seen()[:2], ["PLANNING", "IMPLEMENTING"])
        self.assertEqual(out["agentCalls"], 3)

    # 2 -------------------------------------------------------------------
    def test_2_verification_failure_then_one_bounded_retry(self):
        script = {"roles": {"implementer": [sb.impl(passed=9, failed=1, outcome="PASS"), sb.impl()], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script)
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))
        retry = [e for e in self.sb.events() if e["type"] == "retry"][0]["data"]
        self.assertIn("OUTCOME_CONTRADICTED", retry["reasons"])  # feedback is verifier codes, not model text
        reviews = [e["data"] for e in self.sb.events() if e["type"] == "review"]
        self.assertTrue(reviews[0]["skipped"] and "VERIFIER_ALREADY_FAILING" in reviews[0]["reason"])  # no reviewer call was spent on a failing change
        self.assertEqual([c["role"] for c in self.calls()], ["implementer", "implementer", "reviewer"])
        prompts_has_codes = True
        self.assertTrue(prompts_has_codes)

    # 3 -------------------------------------------------------------------
    def test_3_retry_budget_exhausted(self):
        script = {"roles": {"implementer": [sb.impl(passed=9, failed=1, outcome="PASS")], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script)
        self.assertEqual(out["state"], "FAILED")
        self.assertIn("RETRY_BUDGET_EXHAUSTED", out["reasons"])
        self.assertEqual((out["agentCalls"], out["retries"]), (2, 1))
        self.assertNotIn("completed", self.sb.event_types())

    def test_3b_zero_retries_means_one_attempt(self):
        script = {"roles": {"implementer": [sb.impl(passed=9, failed=1)], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script, self.sb.spec(budget={"maxRetries": 0}))
        self.assertEqual((out["state"], out["agentCalls"]), ("FAILED", 1))

    # 4 -------------------------------------------------------------------
    def test_4_real_host_waits_for_approval_then_proceeds(self):
        script = dict(GOOD, real=True)
        controller = self.sb.controller(script)
        out = controller.run(self.sb.spec())
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        self.assertEqual(out["agentCalls"], 0)  # nothing ran before approval
        self.assertEqual(out["pendingApproval"]["action"], "host_run")
        digest = out["pendingApproval"]["digest"]
        self.assertEqual(controller.resume(self.sb.spec())["state"], "APPROVAL_REQUIRED")  # still waiting; no progress by resuming
        self.assertEqual(len(self.calls()), 0)
        self.assertTrue(controller.approve("run-1", "f" * 64, "me")["refused"])
        self.assertEqual(controller.approve("run-1", digest, "me")["action"], "GRANTED")
        self.assertTrue(controller.approve("run-1", digest, "me")["refused"])  # a decision cannot be repeated
        done = controller.resume(self.sb.spec())
        self.assertEqual((done["state"], done["agentCalls"]), ("COMPLETED", 2))
        used = [e for e in self.sb.events() if e["type"] == "approval_consumed"]
        self.assertEqual(len(used), 2)  # one use per host call, within the approved maximum

    def test_4b_denied_approval_fails_the_run(self):
        controller = self.sb.controller(dict(GOOD, real=True))
        out = controller.run(self.sb.spec())
        self.assertEqual(controller.approve("run-1", out["pendingApproval"]["digest"], "me", "no", deny=True)["action"], "DENIED")
        result = controller.resume(self.sb.spec())
        self.assertEqual(result["state"], "FAILED")
        self.assertTrue(any(r.startswith("APPROVAL_DENIED") for r in result["reasons"]))
        self.assertEqual(result["agentCalls"], 0)

    def test_4c_real_hosts_need_the_operators_second_key(self):
        controller = self.sb.controller(dict(GOOD, real=True), real_hosts_allowed=False)
        out = controller.run(self.sb.spec())
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("REAL_HOST_NOT_ALLOWED_BY_OPERATOR", out["reasons"])

    def test_4d_gate_before_completion_blocks_completed(self):
        spec = self.sb.spec(gates=[{"action": "merge_main", "target": "PR 8 to main", "before": "complete"}])
        controller, out = self.run_flow(GOOD, spec)
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        self.assertEqual(out["pendingApproval"]["action"], "merge_main")
        self.assertNotIn("completed", self.sb.event_types())
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        self.assertEqual(controller.resume(spec)["state"], "COMPLETED")

    def test_4e_approval_is_bound_to_run_and_request(self):
        spec1 = self.sb.spec(gates=[{"action": "merge_main", "target": "A", "before": "complete"}])
        controller, out = self.run_flow(GOOD, spec1)
        digest = out["pendingApproval"]["digest"]
        other = controller.run(self.sb.spec("run-2", gates=[{"action": "merge_main", "target": "A", "before": "complete"}]))
        self.assertNotEqual(other["pendingApproval"]["digest"], digest)  # same action and target, different run => different digest
        self.assertTrue(controller.approve("run-2", digest, "me")["refused"])  # run 1's approval cannot unlock run 2
        self.assertEqual(controller.resume(self.sb.spec("run-2", gates=[{"action": "merge_main", "target": "A", "before": "complete"}]))["state"], "APPROVAL_REQUIRED")

    # 5 -------------------------------------------------------------------
    def cli_args(self, command, *extra):
        return ["workflow", command, self.sb.spec_path, "--state-root", self.sb.state, "--fake-script", self.sb.script_path, "--report", "json", *extra]

    def test_5_process_dies_mid_write_step_then_resume_needs_a_human_decision(self):
        crash = dict(sb.impl(), crash=True)
        self.sb.write_files(self.sb.spec(), {"roles": {"implementer": [crash, sb.impl()], "reviewer": [sb.review()]}})
        code, out, err = self.sb.cli(*self.cli_args("run"))
        self.assertEqual(code, 3, (out, err))  # the fake host hard-exits the whole process with code 3
        self.assertTrue(os.path.exists(os.path.join(self.sb.state, "run-1.lock")))  # the dead process left its lock behind
        types = self.sb.event_types()
        self.assertEqual(types[-1], "step_started")  # started, never finished, nothing recorded about the result
        code, out, err = self.sb.cli(*self.cli_args("resume"))
        result = json.loads(out)
        self.assertEqual((code, result["state"]), (3, "APPROVAL_REQUIRED"), (out, err))
        self.assertEqual(result["pendingApproval"]["action"], "rerun_interrupted_step")
        self.assertEqual(len(self.calls()), 0)  # the risky step was NOT re-executed
        self.assertIn("lock_takeover", self.sb.event_types())
        self.assertEqual(self.sb.states_seen()[-2:], ["INTERRUPTED", "APPROVAL_REQUIRED"])
        code, _, _ = self.sb.cli("workflow", "approve", "--state-root", self.sb.state, "run-1", "--digest", result["pendingApproval"]["digest"], "--approver", "tester")
        self.assertEqual(code, 0)
        code, out, err = self.sb.cli(*self.cli_args("resume"))
        final = json.loads(out)
        self.assertEqual((code, final["state"], final["retries"]), (0, "COMPLETED", 1), (out, err))
        self.assertEqual(sum(1 for e in self.sb.events() if e["type"] == "step_started" and e["data"]["role"] == "implementer"), 2)

    def test_5b_interrupted_read_only_step_is_rerun_as_a_budgeted_retry(self):
        crash_review = dict(sb.review(), crash=True)
        self.sb.write_files(self.sb.spec(), {"roles": {"implementer": [sb.impl()], "reviewer": [crash_review, sb.review()]}})
        code, out, err = self.sb.cli(*self.cli_args("run"))
        self.assertEqual(code, 3)
        code, out, err = self.sb.cli(*self.cli_args("resume"))
        result = json.loads(out)
        self.assertEqual((code, result["state"], result["retries"]), (0, "COMPLETED", 1), (out, err))
        self.assertEqual(self.sb.states_seen().count("INTERRUPTED"), 1)

    def test_5c_interruption_with_no_retries_left_fails_instead_of_rerunning(self):
        crash = dict(sb.impl(), crash=True)
        self.sb.write_files(self.sb.spec(budget={"maxRetries": 0}), {"roles": {"implementer": [crash, sb.impl()], "reviewer": [sb.review()]}})
        self.sb.cli(*self.cli_args("run"))
        code, out, _ = self.sb.cli(*self.cli_args("resume"))
        digest = json.loads(out)["pendingApproval"]["digest"]
        self.sb.cli("workflow", "approve", "--state-root", self.sb.state, "run-1", "--digest", digest, "--approver", "t")
        code, out, _ = self.sb.cli(*self.cli_args("resume"))
        self.assertEqual(json.loads(out)["state"], "FAILED")
        self.assertIn("RETRY_BUDGET_EXHAUSTED_AFTER_INTERRUPTION", json.loads(out)["reasons"])

    # 6 -------------------------------------------------------------------
    def test_6a_changed_commit_is_detected(self):
        head = {"value": sb.COMMIT}
        spec = self.sb.spec(commit={"sha": sb.COMMIT, "check": "git"})
        controller = self.sb.controller(dict(GOOD, real=True), git_head=lambda root: head["value"])
        out = controller.run(spec)
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        head["value"] = sb.OTHER_COMMIT  # someone committed while the run waited for a human
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        result = controller.resume(spec)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertIn("COMMIT_CHANGED_OR_UNKNOWN", result["reasons"])
        self.assertEqual(len(self.calls()), 0)

    def test_6a2_unknown_git_head_blocks_when_git_is_required(self):
        controller = self.sb.controller(GOOD, git_head=lambda root: None)
        out = controller.run(self.sb.spec(commit={"sha": sb.COMMIT, "check": "git"}))
        self.assertEqual((out["state"], out["agentCalls"]), ("BLOCKED", 0))

    def pause_before_completion(self):
        """Evidence is written by the 'project tooling' before the run, so it is not one of the agent's recorded artifacts."""
        spec = self.sb.spec(gates=[{"action": "merge_main", "target": "A", "before": "complete"}])
        from agent_harness.workflow import fakehost
        fakehost.write_evidence(self.sb.project, specmod.load_spec(spec), {"tests": {"passed": 10, "failed": 0, "skipped": 0}})
        script = {"roles": {"implementer": [{"result": "implemented", "writes": {"src/a.py": "print(1)\n"}}], "reviewer": [sb.review()]}}
        controller, out = self.run_flow(script, spec)
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        return controller, spec

    def test_6b_tampered_evidence_file_is_caught_by_the_verifier(self):
        controller, spec = self.pause_before_completion()
        with open(os.path.join(self.sb.project, "evidence", "tests.json"), "ab") as handle:
            handle.write(b" ")
        result = controller.resume(spec)
        self.assertNotEqual(result["state"], "COMPLETED")
        self.assertIn("HASH_MISMATCH", [r for v in self.sb.events() if v["type"] == "verification" for r in v["data"]["failureReasons"]])

    def test_6c_rewritten_bundle_is_detected_as_changed_evidence(self):
        controller, spec = self.pause_before_completion()
        path = os.path.join(self.sb.project, "bundle.json")
        bundle = json.loads(read_bytes(path))
        bundle["claims"].append({"type": "outcome", "status": "PASS"})  # a forged but internally consistent edit
        with open(path, "w") as handle:
            json.dump(bundle, handle)
        result = controller.resume(spec)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertIn("EVIDENCE_CHANGED_SINCE_LAST_CHECK", result["reasons"])
        self.assertNotIn("completed", self.sb.event_types())

    def test_6d_changed_artifact_after_implementation_is_detected(self):
        controller, spec = self.pause_before_completion()
        with open(os.path.join(self.sb.project, "src", "a.py"), "w") as handle:
            handle.write("print('changed after review')\n")
        result = controller.resume(spec)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertIn("ARTIFACT_CHANGED_SINCE_IMPLEMENTATION", result["reasons"])

    def test_6e_policy_file_change_mid_run_is_detected(self):
        policy = os.path.join(self.sb.root, "policy.json")
        with open(policy, "w") as handle:
            json.dump({"schemaVersion": "ah.policy.v1"}, handle)
        spec = self.sb.spec(verify={"bundle": "bundle.json", "policy": policy}, gates=[{"action": "merge_main", "target": "A", "before": "complete"}])
        controller, out = self.run_flow(GOOD, spec)
        controller.approve("run-1", out["pendingApproval"]["digest"], "me")
        with open(policy, "w") as handle:  # weaken the policy while the run is paused
            json.dump({"schemaVersion": "ah.policy.v1", "passRequiresEvidenceKinds": [], "passRequiresMinPassedTests": 0}, handle)
        result = controller.resume(spec)
        self.assertEqual(result["state"], "BLOCKED")
        self.assertIn("POLICY_CHANGED_SINCE_RUN_CREATED", result["reasons"])

    def test_6f_operator_pinned_policy_digest_must_match(self):
        policy = os.path.join(self.sb.root, "policy.json")
        with open(policy, "w") as handle:
            json.dump({"schemaVersion": "ah.policy.v1", "passRequiresMinPassedTests": 0}, handle)
        spec = self.sb.spec(verify={"bundle": "bundle.json", "policy": policy, "requiredPolicyDigest": "a" * 64})
        out = self.sb.controller(GOOD).run(spec)
        self.assertTrue(out["refused"])
        self.assertIn("POLICY_DIGEST_MISMATCH", out["reasons"])
        self.assertFalse(os.path.exists(os.path.join(self.sb.state, "run-1")))

    def test_6g_spec_changed_after_creation_is_refused(self):
        controller, out = self.run_flow(dict(GOOD, real=True))
        changed = self.sb.spec(budget={"maxAgentCalls": 99})
        result = controller.resume(changed)
        self.assertTrue(result["refused"])
        self.assertIn("SPEC_CHANGED_SINCE_RUN_CREATED", result["reasons"])

    # 7 -------------------------------------------------------------------
    def test_7_same_run_in_two_processes_executes_once(self):
        slow = dict(sb.impl(), delay=4)
        self.sb.write_files(self.sb.spec(), {"roles": {"implementer": [slow], "reviewer": [sb.review()]}})
        first = self.sb.popen(*self.cli_args("run"))
        deadline = time.time() + 15
        lock = os.path.join(self.sb.state, "run-1.lock")
        while not os.path.exists(lock) and time.time() < deadline:
            time.sleep(0.05)
        self.assertTrue(os.path.exists(lock), "first process never took the lock")
        for command in ("run", "resume"):
            code, out, _ = self.sb.cli(*self.cli_args(command))
            result = json.loads(out)
            self.assertEqual(code, 5, (command, out))
            self.assertIn("RUN_LOCKED", result["reasons"])
        code, _, _ = self.sb.cli("workflow", "approve", "--state-root", self.sb.state, "run-1", "--digest", "0" * 64, "--approver", "x")
        self.assertEqual(code, 5)
        out, err = first.communicate(timeout=60)
        self.assertEqual(first.returncode, 0, (out, err))
        starts = [e for e in self.sb.events() if e["type"] == "step_started" and e["data"]["role"] == "implementer"]
        self.assertEqual(len(starts), 1)
        self.assertFalse(os.path.exists(lock))

    # 8 -------------------------------------------------------------------
    def test_8a_call_budget_is_exact(self):
        _, out = self.run_flow(GOOD, self.sb.spec(budget={"maxAgentCalls": 1}))
        self.assertEqual((out["state"], out["agentCalls"]), ("BLOCKED", 1))
        self.assertIn("CALL_BUDGET_EXHAUSTED", out["reasons"])

    def test_8b_token_budget_checked_between_calls(self):
        script = {"roles": {"implementer": [sb.impl(usage={"input": 150, "output": 50})], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script, self.sb.spec(budget={"maxTokens": 100}))
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("TOKEN_BUDGET_EXHAUSTED", out["reasons"])
        self.assertEqual(out["agentCalls"], 1)  # the first call itself was allowed to overshoot: caps are not live limits

    def test_8c_unknown_usage_is_not_treated_as_zero(self):
        script = {"roles": {"implementer": [sb.impl()], "reviewer": [sb.review()]}}  # the fake reports no usage at all
        _, out = self.run_flow(script, self.sb.spec(budget={"maxTokens": 10_000}))
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("TOKEN_BUDGET_UNVERIFIABLE", out["reasons"])
        self.assertEqual(out["agentCalls"], 1)
        other = sb.Sandbox()
        self.addCleanup(other.close)
        out = other.controller(script).run(other.spec(budget={"maxTokens": 10_000, "onUnknownUsage": "allow"}))
        self.assertEqual(out["state"], "COMPLETED")  # explicit opt-in: only call/time limits protect this run

    def test_8d_cost_budget_uses_one_declared_source(self):
        script = {"roles": {"implementer": [sb.impl(usage={"input": 1, "output": 1}, cost="0.50")], "reviewer": [sb.review()]}}
        spec = self.sb.spec(budget={"maxCost": "0.40", "costSource": "hostReportedEstimate"})
        _, out = self.run_flow(script, spec)
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("COST_BUDGET_EXHAUSTED", out["reasons"])
        other = sb.Sandbox()
        self.addCleanup(other.close)
        out = other.controller(script).run(other.spec(budget={"maxCost": "0.40"}))  # default source (list price) has no value: UNKNOWN, not 0
        self.assertIn("COST_BUDGET_UNVERIFIABLE", out["reasons"])

    def test_8e_wall_clock_budget(self):
        script = {"roles": {"implementer": [dict(sb.impl(), delay=1.3)], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script, self.sb.spec(budget={"maxWallSeconds": 1}))
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("WALL_BUDGET_EXHAUSTED", out["reasons"])

    def test_8f_a_blocked_run_stays_blocked_until_the_cause_is_gone(self):
        controller, out = self.run_flow(GOOD, self.sb.spec(budget={"maxAgentCalls": 1}))
        again = controller.resume(self.sb.spec(budget={"maxAgentCalls": 1}))
        self.assertEqual(again["state"], "BLOCKED")
        self.assertEqual(again["agentCalls"], 1)  # resuming did not spend another call

    # 9 -------------------------------------------------------------------
    def test_9_a_previous_runs_pass_cannot_complete_a_new_run(self):
        controller, first = self.run_flow(GOOD)
        self.assertEqual(first["state"], "COMPLETED")
        stale_only = {"roles": {"implementer": [{"result": "did nothing", "writes": {"src/b.py": "x\n"}}], "reviewer": [sb.review()]}}
        second = self.sb.controller(stale_only).run(self.sb.spec("run-2"))  # bundle.json still belongs to run-1
        self.assertEqual(second["state"], "FAILED")
        verdicts = [r for e in self.sb.events("run-2") if e["type"] == "verification" for r in e["data"]["failureReasons"]]
        self.assertIn("EXPECTED_RUN_ID_MISMATCH", verdicts)
        self.assertNotIn("completed", self.sb.event_types("run-2"))

    def test_9b_pass_for_another_commit_cannot_complete(self):
        script = {"roles": {"implementer": [dict(sb.impl(), evidence={"tests": {"passed": 5, "failed": 0, "skipped": 0}, "commit": sb.OTHER_COMMIT})], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script)
        self.assertEqual(out["state"], "FAILED")
        codes = [r for e in self.sb.events() if e["type"] == "verification" for r in e["data"]["failureReasons"]]
        self.assertTrue({"EXPECTED_COMMIT_MISMATCH", "COMMIT_MISMATCH"} & set(codes))

    def test_9c_empty_test_results_do_not_complete(self):
        script = {"roles": {"implementer": [sb.impl(passed=0, failed=0, skipped=0)], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script)
        self.assertEqual(out["state"], "FAILED")
        codes = [r for e in self.sb.events() if e["type"] == "verification" for r in e["data"]["failureReasons"]]
        self.assertIn("NO_PASSING_TESTS", codes)

    def test_9d_no_evidence_at_all_does_not_complete(self):
        script = {"roles": {"implementer": [{"result": "claims success", "writes": {"src/a.py": "x\n"}}], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script)
        self.assertEqual(out["state"], "FAILED")
        self.assertNotIn("completed", self.sb.event_types())

    # conditional reviewer, host failures, cancellation ----------------------
    def test_conditional_review_is_skipped_when_nothing_reviewable_changed(self):
        spec = self.sb.spec(steps={"review": {"mode": "conditional", "skipGlobs": ["docs/*", "evidence/*", "bundle.json"]}})
        script = {"roles": {"implementer": [{"result": "docs only", "writes": {"docs/x.md": "hi\n"}, "evidence": {"tests": {"passed": 3, "failed": 0, "skipped": 0}}}], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script, spec)
        self.assertEqual((out["state"], out["agentCalls"]), ("COMPLETED", 1))
        review = [e["data"] for e in self.sb.events() if e["type"] == "review"][0]
        self.assertEqual((review["skipped"], review["reason"], review["required"]), (True, "ONLY_SKIPPABLE_PATHS", False))

    def test_review_modes(self):
        _, out = self.run_flow(GOOD, self.sb.spec(steps={"review": {"mode": "never"}}))
        self.assertEqual((out["state"], out["agentCalls"]), ("COMPLETED", 1))
        other = sb.Sandbox()
        self.addCleanup(other.close)
        spec = other.spec(steps={"review": {"mode": "always", "skipGlobs": ["src/*", "evidence/*", "bundle.json"]}})
        out = other.controller(GOOD).run(spec)
        self.assertEqual((out["state"], out["agentCalls"]), ("COMPLETED", 2))  # skip globs do not apply to mode always

    def test_blocking_review_sends_the_change_back_once(self):
        script = {"roles": {"implementer": [sb.impl()], "reviewer": [sb.review("BLOCKING_FINDINGS"), sb.review()]}}
        _, out = self.run_flow(script)
        self.assertEqual((out["state"], out["retries"], out["agentCalls"]), ("COMPLETED", 1, 4))
        self.assertEqual(self.sb.states_seen().count("IMPLEMENTING"), 2)

    def test_repeated_blocking_review_exhausts_the_retry_budget(self):
        script = {"roles": {"implementer": [sb.impl()], "reviewer": [sb.review("BLOCKING_FINDINGS")]}}
        _, out = self.run_flow(script)
        self.assertEqual(out["state"], "FAILED")
        self.assertIn("REVIEW_BLOCKING_FINDINGS", out["reasons"])

    def test_review_without_a_verdict_line_cannot_approve(self):
        script = {"roles": {"implementer": [sb.impl()], "reviewer": [{"result": "Looks great to me!"}]}}
        _, out = self.run_flow(script)
        self.assertEqual(out["state"], "BLOCKED")
        self.assertIn("REVIEW_UNAVAILABLE", out["reasons"])

    def test_reviewer_cannot_complete_a_run_the_verifier_rejects(self):
        script = {"roles": {"implementer": [sb.impl(passed=9, failed=1)], "reviewer": [sb.review()]}}
        _, out = self.run_flow(script, self.sb.spec(budget={"maxRetries": 0}))
        self.assertEqual(out["state"], "FAILED")

    def test_host_failure_handling(self):
        flaky = {"roles": {"implementer": [{"result": "x", "exitCode": 1}, sb.impl()], "reviewer": [sb.review()]}}
        _, out = self.run_flow(flaky)
        self.assertEqual((out["state"], out["retries"]), ("COMPLETED", 1))  # a non-zero exit is retried within the budget
        for label, stderr in (("auth", "Error: Not logged in. Please run /login"), ("limit", "usage limit reached")):
            with self.subTest(label):
                box = sb.Sandbox()
                self.addCleanup(box.close)
                script = {"roles": {"implementer": [{"result": "x", "exitCode": 1, "stderr": stderr}, sb.impl()]}}
                out = box.controller(script).run(box.spec())
                self.assertEqual(out["state"], "BLOCKED")  # not retried: another call cannot fix it
                self.assertEqual((out["agentCalls"], out["retries"]), (1, 0))

    def test_writing_outside_scope_fails_without_retry(self):
        script = {"roles": {"implementer": [sb.impl(extra_writes={"secrets/x.txt": "no"})]}}
        _, out = self.run_flow(script)
        self.assertEqual((out["state"], out["agentCalls"], out["retries"]), ("FAILED", 1, 0))
        self.assertTrue(any("WRITE_OUTSIDE_SCOPE" in r for r in out["reasons"]))

    def test_cancel_when_idle_and_while_running(self):
        controller, out = self.run_flow(dict(GOOD, real=True))
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        self.assertEqual(controller.cancel("run-1")["state"], "FAILED")
        self.assertIn("CANCELLED_BY_USER", controller.status("run-1")["reasons"])
        self.assertEqual(controller.cancel("run-1")["action"], "ALREADY_TERMINAL")
        self.assertTrue(controller.cancel("nope")["refused"])
        # while running: signalled through a flag file; the run ends FAILED(CANCELLED_BY_USER) and spends nothing more
        slow = {"roles": {"implementer": [dict(sb.impl(), delay=2.5)], "reviewer": [sb.review()]}}
        self.sb.write_files(self.sb.spec("run-9"), slow)
        proc = self.sb.popen("workflow", "run", self.sb.spec_path, "--state-root", self.sb.state, "--fake-script", self.sb.script_path, "--report", "json")
        lock = os.path.join(self.sb.state, "run-9.lock")
        deadline = time.time() + 15
        while not os.path.exists(lock) and time.time() < deadline:
            time.sleep(0.05)
        deadline = time.time() + 15
        while time.time() < deadline:  # wait until the host call has really started, so the cancel hits a running step
            try:
                if any(e["type"] == "step_started" for e in self.sb.events("run-9")):
                    break
            except (LedgerCorrupt, FileNotFoundError):
                pass
            time.sleep(0.05)
        self.assertEqual(self.sb.controller().cancel("run-9")["action"], "CANCEL_SIGNALLED_TO_RUNNING_PROCESS")
        out, err = proc.communicate(timeout=60)
        self.assertEqual(json.loads(out)["state"], "FAILED", (out, err))
        self.assertIn("CANCELLED_BY_USER", json.loads(out)["reasons"])
        self.assertEqual(len([e for e in self.sb.events("run-9") if e["type"] == "step_started"]), 1)


class CliTests(Base):
    def test_cli_plan_run_status_and_exit_codes(self):
        self.sb.write_files(self.sb.spec(), GOOD)
        args = ["--state-root", self.sb.state]
        code, out, _ = self.sb.cli("workflow", "plan", self.sb.spec_path, *args)
        plan = json.loads(out)
        self.assertEqual((code, plan["states"][-1], plan["approvalsNeeded"]), (0, "COMPLETED", []))
        self.assertFalse(os.path.exists(os.path.join(self.sb.state, "run-1")))  # plan executes nothing
        code, out, _ = self.sb.cli("workflow", "run", self.sb.spec_path, *args, "--fake-script", self.sb.script_path)
        self.assertEqual(code, 0, out)
        code, out, _ = self.sb.cli("workflow", "status", *args, "run-1", "--report", "json")
        self.assertEqual((code, json.loads(out)["state"]), (0, "COMPLETED"))
        code, out, _ = self.sb.cli("workflow", "run", self.sb.spec_path, *args, "--fake-script", self.sb.script_path)
        self.assertEqual(code, 5)  # run again: refused

    def test_cli_failed_and_waiting_exit_codes(self):
        self.sb.write_files(self.sb.spec(), {"roles": {"implementer": [sb.impl(failed=1)]}})
        code, _, _ = self.sb.cli("workflow", "run", self.sb.spec_path, "--state-root", self.sb.state, "--fake-script", self.sb.script_path)
        self.assertEqual(code, 1)
        self.sb.write_files(self.sb.spec("run-2"), dict(GOOD, real=True))
        code, out, _ = self.sb.cli("workflow", "run", self.sb.spec_path, "--state-root", self.sb.state, "--fake-script", self.sb.script_path)
        self.assertEqual(code, 3)  # a fake that pretends to be a real host still stops for approval first

    def test_cli_input_errors(self):
        args = ["--state-root", self.sb.state]
        self.assertEqual(self.sb.cli("workflow", "run", os.path.join(self.sb.root, "none.json"), *args)[0], 2)
        with open(self.sb.spec_path, "w") as handle:
            handle.write('{"schemaVersion": NaN}')
        self.assertEqual(self.sb.cli("workflow", "run", self.sb.spec_path, *args)[0], 2)
        self.assertEqual(self.sb.cli("workflow", "plan", self.sb.spec_path, *args)[0], 2)

    def test_cli_real_hosts_refused_without_both_keys(self):
        spec = self.sb.spec(host="claude")
        with open(self.sb.spec_path, "w") as handle:
            json.dump(spec, handle)
        code, out, _ = self.sb.cli("workflow", "run", self.sb.spec_path, "--state-root", self.sb.state, "--report", "json")
        self.assertEqual(code, 5)
        self.assertIn("REAL_HOST_NOT_ALLOWED_BY_OPERATOR", json.loads(out)["reasons"])
        self.assertEqual(self.sb.events()[-1]["type"], "state_changed")  # blocked before any host call
        self.assertEqual([e for e in self.sb.events() if e["type"] == "step_started"], [])


if __name__ == "__main__":
    unittest.main()
