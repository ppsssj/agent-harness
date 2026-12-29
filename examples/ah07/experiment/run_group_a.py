#!/usr/bin/env python3
"""Group A: plain Claude Code, one call, no harness features. Makes ONE real Claude Code call (subscription login only).

The call uses the same host adapter flags as the harness (so the tool set and the sandboxing are equal: Read, Grep, Glob, Edit, Write; no shell),
the same task text, the same write scope and the same timeout. There is no context pack, no formatter, no retry and no reviewer: this is the
"plain" baseline. The independent evaluation (evaluate_clone.py) is run separately afterwards.

Usage: AH_ALLOW_REAL_HOST_EXECUTION=1 python run_group_a.py --clone DIR --base DIR --commit SHA
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..", "tools")))
import task  # noqa: E402
from agent_harness import roles, trace  # noqa: E402
from agent_harness.hosts import contract as hc, process  # noqa: E402
from agent_harness.hosts.claude import ClaudeCodeAdapter  # noqa: E402
from agent_harness.workflow import usage_report  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clone", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--commit", required=True)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args(argv)
    if os.environ.get("AH_ALLOW_REAL_HOST_EXECUTION") != "1":
        raise SystemExit("set AH_ALLOW_REAL_HOST_EXECUTION=1 to allow the one real call")
    clone, base = os.path.abspath(args.clone), os.path.abspath(args.base)
    head = subprocess.run(["git", "-C", clone, "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    dirty = subprocess.run(["git", "-C", clone, "status", "--porcelain"], capture_output=True, text=True, check=True).stdout.strip()
    if head != args.commit or dirty:
        raise SystemExit("the clone must be clean and at the pinned commit")
    os.makedirs(base)
    env, forbidden = process.build_child_env()
    if forbidden:
        raise SystemExit("credential environment variables are present; refusing")
    adapter = ClaudeCodeAdapter()
    adapter.stream = True  # same result event, plus the per-turn stream for the trace
    policy = roles.policy_for("implementer", write_scope=task.SCOPE, approval_id="approval-ah07c-group-a-owner-chat")
    request = hc.HostRequest(task_id="p3a-1b-a", run_id="p3a-1b-a-run-1", project_root=clone, role="implementer", prompt=task.TASK_TEXT,
                             timeout_s=float(args.timeout), policy=policy, log_root=os.path.join(base, "host-logs"))
    started = time.monotonic()
    result = adapter.run(request)
    duration_ms = int((time.monotonic() - started) * 1000)
    slim = {k: result.get(k) for k in ("executionStatus", "exitCode", "failureReasons", "policyViolations", "changedPaths", "telemetry", "telemetryStatus",
                                       "resultPath", "timedOut", "cancelled", "unsupported")}
    slim.update(role="implementer", step="implement", callIndex=0, durationMs=duration_ms, promptBytes=len(task.TASK_TEXT.encode("utf-8")), host=adapter.name)
    stdout_path = result.get("stdoutPath")
    if stdout_path and os.path.isfile(stdout_path):
        with open(stdout_path, "rb") as handle:
            slim["trace"] = trace.summarize_claude_stream(handle.read())
    report = usage_report.usage_report([{"seq": 1, "type": "host_call", "data": slim}])
    report["group"] = "A"
    report["hostStatus"] = {k: slim[k] for k in ("executionStatus", "failureReasons", "policyViolations", "changedPaths", "timedOut")}
    with open(os.path.join(base, "group-a-usage.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(report, indent=2, default=str) + "\n")
    print(json.dumps({"hostStatus": report["hostStatus"], "totals": report["totals"], "durationMs": duration_ms}, indent=2, default=str))
    return 0 if result.get("executionStatus") == hc.SUCCEEDED else 1


if __name__ == "__main__":
    sys.exit(main())
