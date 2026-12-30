"""AH-13: an optional heavy check that the owner does not approve is NOT_RUN; it does not fail the run. Required checks are never weakened.

The contract under test (workflow controller, checks step):
- a heavy check that is in the profile's required checks needs an approval; denied or missing -> the run does not complete (FAILED when denied, paused while asked);
- a heavy check that is NOT required: granted -> it runs; denied -> NOT_RUN with reason APPROVAL_DENIED, recorded in the ledger, the run goes on; no answer yet -> the run
  pauses and asks (it is never skipped silently);
- a denial never turns into a pass, never hides a failing required check, and is not the same thing as cancelling the run.
Offline: scripted fake hosts and ordinary local programs. No AI call.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "tools"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "examples", "ah04"))

import test_preflight as tp  # noqa: E402
from agent_harness.workflow import controller as ctl, fakehost  # noqa: E402
from test_runner import BAD_SRC, GOOD_SRC, UNIT, write  # noqa: E402

HEAVY = {"id": "host-tests", "argv": ["python", "-c", "import sys; sys.exit(0)"], "produces": "check", "heavy": True, "timeoutSeconds": 60}
HEAVY_FAILING = dict(HEAVY, argv=["python", "-c", "import sys; sys.exit(3)"])


class Base(tp.WorkflowBase):
    def start(self, heavy=HEAVY, required=("unit-tests",), script=None):
        """Run until the first pause. Returns (controller, spec, outcome)."""
        spec = self.spec_with([UNIT, heavy], required)
        write(os.path.join(self.project, "src", "mod.py"), BAD_SRC)
        self.prompts = []
        controller = ctl.Controller(self.box.state, fakehost.make_factory(script or self.script(GOOD_SRC), prompts=self.prompts), real_hosts_allowed=True)
        return controller, spec, controller.run(spec)

    def answer(self, controller, spec, outcome, deny):
        digest = outcome["pendingApproval"]["digest"] if outcome.get("pendingApproval") else controller.status(spec["runId"])["pendingApproval"]["digest"]
        controller.approve(spec["runId"], digest, "tester", deny=deny)
        return controller.resume(spec)

    def check_status(self, check_id):
        finished = [e["data"] for e in self.box.events() if e["type"] == "checks_finished" and e["data"].get("commands")]
        return {c["id"]: (c["status"], c["reasons"]) for c in finished[-1]["commands"]}[check_id]

    def event_types(self):
        return [e["type"] for e in self.box.events()]


class OptionalHeavyCheckTests(Base):
    def test_no_answer_yet_pauses_and_asks_instead_of_skipping_silently(self):
        controller, spec, out = self.start()
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        self.assertIn("APPROVAL_REQUIRED:heavy_host_test", out["reasons"])
        self.assertNotIn("checks_finished", self.event_types())  # nothing was judged while the question is open

    def test_denied_optional_check_is_not_run_and_the_run_can_complete(self):
        controller, spec, out = self.start()
        out = self.answer(controller, spec, out, deny=True)
        self.assertEqual(out["state"], "COMPLETED", out)
        self.assertEqual(self.check_status("host-tests"), ("NOT_RUN", ["APPROVAL_DENIED"]))
        self.assertEqual(self.check_status("unit-tests")[0], "PASS")  # the required check really ran and passed
        self.assertEqual([e["data"] for e in self.box.events() if e["type"] == "optional_check_not_run"], [{"id": "host-tests", "reason": "APPROVAL_DENIED"}])

    def test_granted_optional_check_runs_and_is_judged(self):
        controller, spec, out = self.start()
        out = self.answer(controller, spec, out, deny=False)
        self.assertEqual(out["state"], "COMPLETED", out)
        self.assertEqual(self.check_status("host-tests"), ("PASS", []))
        self.assertNotIn("optional_check_not_run", self.event_types())

    def test_a_denied_optional_check_never_counts_as_a_pass_and_never_hides_a_failure(self):
        # the optional check is denied AND the required unit test still fails (the fake implementer writes the bad source again): the run must not complete
        controller, spec, out = self.start(script=self.script(BAD_SRC, BAD_SRC))
        out = self.answer(controller, spec, out, deny=True)
        self.assertNotEqual(out["state"], "COMPLETED")
        self.assertIn("REQUIRED_CHECK_FAILED", out["reasons"])
        self.assertEqual(self.check_status("host-tests")[0], "NOT_RUN")

    def test_a_failing_optional_check_that_was_granted_is_still_not_a_required_failure_but_is_reported(self):
        controller, spec, out = self.start(heavy=HEAVY_FAILING)
        out = self.answer(controller, spec, out, deny=False)
        self.assertEqual(self.check_status("host-tests")[0], "FAIL")  # recorded as it is; it is not in the required list, so it does not decide the verdict
        self.assertEqual(out["state"], "COMPLETED", out)


class RequiredHeavyCheckTests(Base):
    def test_a_required_heavy_check_that_is_denied_fails_the_run_as_before(self):
        controller, spec, out = self.start(required=("unit-tests", "host-tests"))
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        out = self.answer(controller, spec, out, deny=True)
        self.assertEqual(out["state"], "FAILED")
        self.assertIn("APPROVAL_DENIED:heavy_host_test", out["reasons"])
        self.assertNotIn("optional_check_not_run", self.event_types())  # a required check is never "optional"

    def test_a_required_heavy_check_that_is_granted_runs_and_decides(self):
        controller, spec, out = self.start(required=("unit-tests", "host-tests"))
        out = self.answer(controller, spec, out, deny=False)
        self.assertEqual(out["state"], "COMPLETED", out)
        self.assertEqual(self.check_status("host-tests"), ("PASS", []))


class CancelIsNotDenialTests(Base):
    def test_cancelling_a_run_that_waits_for_an_optional_answer_is_a_cancellation_not_a_denial(self):
        controller, spec, out = self.start()
        self.assertEqual(out["state"], "APPROVAL_REQUIRED")
        controller.cancel(spec["runId"])
        status = controller.status(spec["runId"])
        self.assertNotIn("APPROVAL_DENIED:heavy_host_test", status.get("reasons", []))
        self.assertNotIn("optional_check_not_run", self.event_types())
        self.assertNotEqual(status["state"], "COMPLETED")


class RunnerReasonTests(unittest.TestCase):
    def test_the_runner_names_the_reason_a_heavy_check_was_not_run(self):
        import tempfile
        from agent_harness import runner
        root = tempfile.mkdtemp(prefix="ah13-heavy-")
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        project = os.path.join(root, "p")
        os.makedirs(project)
        commands = runner.validate_commands({"allowedExecutables": ["python"], "verify": [dict(HEAVY)]})
        for kwargs, reason in (({}, "APPROVAL_REQUIRED"), ({"denied_heavy": ["host-tests"]}, "APPROVAL_DENIED")):
            out = os.path.join(root, "o-" + reason)
            result = runner.run_checks(commands, project, "run-1", "task-1", "proj", "a" * 40, out, **kwargs)
            self.assertEqual([(c["status"], c["reasons"]) for c in result["commands"]], [("NOT_RUN", [reason])])
            self.assertFalse(result["allPass"])


if __name__ == "__main__":
    unittest.main()
