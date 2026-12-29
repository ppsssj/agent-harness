"""A Claude Code adapter that also records WHEN usage reaches the stream, for the AH-09 real calls that do not go through the controller.

Same flags and safeguards as the harness adapter (it is a subclass; nothing is loosened). It only adds a sampler to the process monitor:
every poll (about every half second) it records the elapsed time, the input-side tokens of the responses completed so far and their count.
That timeline answers a question the logs could not: whether the real CLI delivers each response's usage while it is still working.
"""
import os
import sys
import time

sys.path.insert(0, os.environ.get("AH_TOOLS_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))

from agent_harness.hosts import stream_usage  # noqa: E402
from agent_harness.hosts.claude import ClaudeCodeAdapter  # noqa: E402


class SamplingAdapter(ClaudeCodeAdapter):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.stream = True
        self.samples = []

    def monitor_for(self, request):
        cap = request.policy.max_input_tokens_per_call
        started = time.monotonic()
        self.samples = []

        def monitor(data):
            total, responses = stream_usage.input_side_tokens(data)
            self.samples.append({"seconds": round(time.monotonic() - started, 2), "inputSideTokens": total, "responses": responses, "streamBytes": len(data)})
            if cap is not None and total >= cap:
                return "STREAM_INPUT_TOKEN_CAP:%d" % total
            return None

        return monitor
