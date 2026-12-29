"""Offline sandbox for AH-04 tests and the demo: temp project and state dirs, fake host scripts, controller helpers.

Nothing here starts a real host. 'Evidence' is written by the fake implementer step to imitate the project's own
test tooling; see workflow/fakehost.py.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.environ.get("AH_TOOLS_DIR") or os.path.join(HERE, "..", "..", "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

from agent_harness.workflow import controller as ctl  # noqa: E402
from agent_harness.workflow import fakehost  # noqa: E402
from agent_harness.workflow.ledger import Ledger  # noqa: E402

COMMIT = "0123456789abcdef0123456789abcdef01234567"
OTHER_COMMIT = "fedcba9876543210fedcba9876543210fedcba98"
AH = os.path.join(os.path.abspath(TOOLS), "ah.py")


def impl(passed=10, failed=0, skipped=0, outcome="PASS", usage=None, cost=None, extra_writes=None, **more):
    """A fake implementer call: writes a source file and (like the project's test tooling) an evidence bundle."""
    sc = {"result": "implemented", "writes": dict({"src/a.py": "print(1)\n"}, **(extra_writes or {})),
          "evidence": {"tests": {"passed": passed, "failed": failed, "skipped": skipped}, "outcome": outcome}}
    if usage is not None:
        sc["usage"] = usage
    if cost is not None:
        sc["cost"] = cost
    sc.update(more)
    return sc


def review(verdict="NO_BLOCKING_FINDINGS", usage=None, **more):
    sc = {"result": "Reviewed.\nVERDICT: %s" % verdict}
    if usage is not None:
        sc["usage"] = usage
    sc.update(more)
    return sc


class Sandbox:
    def __init__(self, prefix="ah04-"):
        self.root = tempfile.mkdtemp(prefix=prefix)
        self.project = os.path.join(self.root, "project")
        self.state = os.path.join(self.root, "state")
        os.makedirs(self.project)
        self.script_path = os.path.join(self.root, "script.json")
        self.spec_path = os.path.join(self.root, "spec.json")

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def spec(self, run_id="run-1", **over):
        spec = {"schemaVersion": "ah.workflow.v1", "taskId": "task-1", "runId": run_id, "projectId": "demo", "projectRoot": self.project,
                "commit": {"sha": COMMIT, "check": "none"}, "host": "fake",
                "steps": {"implement": {"prompt": "Implement the feature.", "writeScope": ["src/*", "evidence/*", "bundle.json", "docs/*"]},
                          "review": {"mode": "conditional"}},
                "verify": {"bundle": "bundle.json"}, "budget": {"maxAgentCalls": 6, "maxRetries": 1}, "hostTimeoutSeconds": 30}
        for key, value in over.items():
            if isinstance(value, dict) and isinstance(spec.get(key), dict):
                spec[key] = dict(spec[key], **value)
            else:
                spec[key] = value
        return spec

    def controller(self, script=None, git_head=None, real_hosts_allowed=True, clock=None, prompts=None):
        kwargs = {"real_hosts_allowed": real_hosts_allowed}
        if git_head is not None:
            kwargs["git_head"] = git_head
        if clock is not None:
            kwargs["clock"] = clock
        return ctl.Controller(self.state, fakehost.make_factory(script or {}, prompts=prompts), **kwargs)

    def events(self, run_id="run-1"):
        return Ledger(self.state, run_id).read()

    def event_types(self, run_id="run-1"):
        return [e["type"] for e in self.events(run_id)]

    def event_types_safe(self, run_id="run-1"):
        """Like event_types, but tolerant of reading while another thread or process is appending."""
        try:
            return self.event_types(run_id)
        except Exception:
            return []

    def states_seen(self, run_id="run-1"):
        return [e["data"]["to"] for e in self.events(run_id) if e["type"] == "state_changed"]

    def write_files(self, spec, script):
        with open(self.spec_path, "w", encoding="utf-8") as handle:
            json.dump(spec, handle)
        with open(self.script_path, "w", encoding="utf-8") as handle:
            json.dump(script, handle)

    def cli(self, *args):
        done = subprocess.run([sys.executable, "-I", AH, *args], capture_output=True, text=True, encoding="utf-8")
        return done.returncode, done.stdout, done.stderr

    def popen(self, *args):
        return subprocess.Popen([sys.executable, "-I", AH, *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")

    def approve_pending(self, outcome, run_id="run-1", approver="tester"):
        digest = outcome["pendingApproval"]["digest"]
        return self.controller().approve(run_id, digest, approver)
