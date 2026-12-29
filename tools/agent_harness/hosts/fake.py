"""FakeAdapter: exercises the whole adapter pipeline with scripted output and no process, network, or cost."""
import os
from dataclasses import dataclass, field
from typing import Dict, Optional

from . import process
from .base import HostAdapter
from .claude import ClaudeCodeAdapter
from .codex import CodexAdapter


@dataclass
class Scenario:
    stdout: bytes = b""
    stderr: bytes = b""
    exit_code: Optional[int] = 0
    timed_out: bool = False
    cancelled: bool = False
    spawn_error: Optional[str] = None
    duration_ms: int = 5
    delay_s: float = 0.0      # really sleep, to hold a run open (concurrency tests)
    crash: bool = False       # hard-exit the whole process mid-call (crash/resume tests)
    writes: Dict[str, bytes] = field(default_factory=dict)  # relative path -> content written into project_root
    preflight: Optional[dict] = None


class FakeAdapter(HostAdapter):
    """flavor selects which real adapter's argv builder and output parser are exercised."""

    def __init__(self, scenario, flavor="claude", real=False, supported_models=None, env=None):
        super().__init__(command_prefix=["fake-host"], env=env)
        self.scenario = scenario
        self._inner = (ClaudeCodeAdapter if flavor == "claude" else CodexAdapter)(command_prefix=["fake-host"], env=env)
        self.name = "fake-" + flavor
        self.real = real
        self.telemetry_format = self._inner.telemetry_format
        self.supported_models = set(supported_models) if supported_models is not None else None
        self.capabilities = dict(self._inner.capabilities, fake="true: no real host is contacted")
        self.spawned = 0

    def command_prefix(self):
        return ["fake-host"]

    def build_argv(self, request, workdir):
        tail, unsupported = self._inner.build_argv(request, workdir)
        if self.supported_models is not None and request.model_preference not in (None, *self.supported_models):
            unsupported = list(unsupported) + ["MODEL_NOT_SUPPORTED"]
        return tail, unsupported

    def preflight(self, env, request):
        return self.scenario.preflight or {"ok": True, "authMethod": "claude.ai", "reasons": [], "version": "fake"}

    def classify(self, outcome, request):
        return self._inner.classify(outcome, request)

    def execute(self, argv, request, env, stdout_path, stderr_path, cancel_event):
        self.spawned += 1
        s = self.scenario
        if s.delay_s:
            import time
            time.sleep(s.delay_s)
        if s.crash:
            os._exit(3)
        outcome = process.ProcessOutcome(exit_code=s.exit_code, timed_out=s.timed_out, cancelled=s.cancelled,
                                         spawn_error=s.spawn_error, duration_ms=s.duration_ms,
                                         stdout=s.stdout, stderr=s.stderr, stdout_path=stdout_path, stderr_path=stderr_path)
        for rel, content in s.writes.items():
            target = os.path.join(request.project_root, *rel.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as handle:
                handle.write(content)
        from . import redact
        for data, path in ((s.stdout, stdout_path), (s.stderr, stderr_path)):
            cleaned, n = redact.redact_bytes(data)
            outcome.redactions += n
            if path != os.devnull:
                with open(path, "wb") as handle:
                    handle.write(cleaned)
        return outcome
