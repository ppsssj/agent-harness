#!/usr/bin/env python3
"""AH-09 session-reuse experiment: a fresh session with compact failure context (S1) against resuming the implementer's own session (S2).

At most FOUR real Claude Code calls (prep and retry for each arm), 120 s per call, 100,000 known tokens in total, subscription login only. This is an
EXPERIMENT-ONLY path: the harness adapter keeps refusing --resume everywhere else. The calls use the harness adapter's own argv (same tools, same
sandboxing flags), with exactly two edits that this file makes visibly: the prep calls keep the session on disk, and the S2 retry adds --resume <id>.
Each call is monitored for its input-side tokens (the stream cap) and the arrival time of each response's usage is recorded.

Usage: AH_ALLOW_REAL_HOST_EXECUTION=1 python session_experiment.py --base DIR --ledger FILE [--mock-dir DIR]   (--mock-dir is for offline tests only)
"""
import argparse
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
for extra in (HERE, os.path.join(HERE, ".."), os.path.join(HERE, "..", "..", "ah08"), os.path.join(HERE, "..", "..", "..", "tools")):
    sys.path.insert(0, os.path.abspath(extra))
import analyze_calls  # noqa: E402
import budget_ledger  # noqa: E402
import fixture  # noqa: E402
from agent_harness import roles, runner, telemetry, trace  # noqa: E402
from agent_harness.hosts import base as hb, contract as hc, process, stream_usage  # noqa: E402
from agent_harness.hosts.claude import ClaudeCodeAdapter  # noqa: E402
from agent_harness.workflow import usage_report  # noqa: E402

EXPERIMENT_TOKENS = 100000
MAX_CALLS = 4
CALL_TIMEOUT = 120
REQUIREMENTS_CHECK = os.path.join(HERE, "requirements_check.py")


class Experiment:
    def __init__(self, base, ledger, mock_dir=None):
        self.base, self.ledger, self.mock_dir = os.path.abspath(base), ledger, mock_dir
        self.calls, self.known, self.log = 0, 0, []
        self.adapter = ClaudeCodeAdapter()
        self.adapter.stream = True
        self.env, forbidden = process.build_child_env()
        if forbidden:
            raise SystemExit("credential environment variables are present; refusing")

    # ---- one real call ------------------------------------------------------------------------------------------------------------
    def call(self, arm, label, cwd, prompt, resume_id=None, persist=True):
        if self.calls >= MAX_CALLS:
            return {"label": label, "blocked": "CALL_LIMIT_REACHED"}
        remaining = EXPERIMENT_TOKENS - self.known
        ok, why = budget_ledger.may_start(self.ledger, need_tokens=1000)
        if remaining < 1000 or not ok:
            return {"label": label, "blocked": why or "EXPERIMENT_TOKEN_BUDGET_EXHAUSTED"}
        cap = max(1000, min(remaining, budget_ledger.remaining(self.ledger)["tokens"]))
        policy = roles.policy_for("implementer", write_scope=fixture.SCOPE, approval_id="approval-ah09-session-owner-chat", max_input_tokens=cap)
        out_dir = os.path.join(self.base, "calls", "%s-%s" % (arm, label))
        os.makedirs(out_dir)
        request = hc.HostRequest(task_id="ah09-%s-%s" % (arm, label), run_id="ah09-session-1", project_root=cwd, role="implementer", prompt=prompt,
                                 timeout_s=float(CALL_TIMEOUT), policy=policy, log_root=out_dir)
        hc.validate_request(request)
        mock_prefix = ([sys.executable, os.path.join(HERE, "..", "..", "..", "tests", "python", "mock_host.py"), os.path.join(self.mock_dir, "%s-%s.json" % (arm, label))]
                       if self.mock_dir else None)
        adapter = ClaudeCodeAdapter(command_prefix=mock_prefix) if mock_prefix else self.adapter  # the mock replaces only the executable, never the flags
        adapter.stream = True
        tail, _ = adapter.build_argv(request, cwd)
        tail = list(tail)
        edits = []
        if persist:
            tail.remove("--no-session-persistence")  # the one session that a resume needs must be kept on disk
            edits.append("session kept on disk")
        if resume_id:
            tail += ["--resume", resume_id]
            edits.append("--resume")
        argv = list(mock_prefix or adapter.command_prefix()) + tail
        if process.is_batch_shim(argv[0]) and not process.argv_is_batch_safe(argv):
            raise SystemExit("unsafe characters for a batch shim")
        pre = adapter.preflight(self.env, request)
        if not pre["ok"]:
            return {"label": label, "blocked": "PREFLIGHT:" + ",".join(pre["reasons"])}
        before = hb.snapshot_tree(cwd)
        stdout_path, stderr_path = os.path.join(out_dir, "stdout.log"), os.path.join(out_dir, "stderr.log")
        samples, started = [], time.monotonic()

        def monitor(data):
            total, responses = stream_usage.input_side_tokens(data)
            samples.append({"seconds": round(time.monotonic() - started, 2), "inputSideTokens": total, "responses": responses})
            return "STREAM_INPUT_TOKEN_CAP:%d" % total if total >= cap else None

        outcome = process.run_process(argv, cwd, self.env, prompt.encode("utf-8"), CALL_TIMEOUT, stdout_path, stderr_path, 8 * 1024 * 1024, None, monitor=monitor)
        self.calls += 1
        after = hb.snapshot_tree(cwd)
        changed = hb.changed_paths(before, after) if before is not None and after is not None else None
        violations = [p for p in (changed or []) if not hb.path_allowed(p, fixture.SCOPE)]
        events, _, _ = telemetry.parse_events(outcome.stdout) if outcome.stdout else ([], False, 0)
        result = next((e for e in reversed(events) if e.get("type") == "result"), None)
        record = None
        if result is not None:
            try:
                record = telemetry.normalize(outcome.stdout, "claude-json", run_id="ah09-session-1", agent_role="implementer", execution_mode="subscription-cli")
            except Exception as exc:  # noqa: BLE001 - a telemetry failure must be reported, never hidden
                record = None
                edits.append("TELEMETRY_ERROR:" + exc.__class__.__name__)
        slim = {"executionStatus": "SUCCEEDED" if (result and result.get("is_error") is False and outcome.exit_code == 0 and not outcome.monitor_stop) else "FAILED",
                "failureReasons": ([outcome.monitor_stop.split(":")[0]] if outcome.monitor_stop else []) + (["TIMEOUT"] if outcome.timed_out else []),
                "policyViolations": violations, "changedPaths": changed, "telemetry": record, "step": "implement", "role": "implementer", "host": "claude-code",
                "durationMs": outcome.duration_ms, "promptBytes": len(prompt.encode("utf-8"))}
        if outcome.stdout:
            slim["trace"] = trace.summarize_claude_stream(outcome.stdout)
        report = usage_report.usage_report([{"seq": 1, "type": "host_call", "data": slim}])
        unknown = bool(report["totals"]["unknownUsageCalls"])
        known = None if unknown else report["totals"]["knownTokens"]
        if known is not None:
            self.known += known
        budget_ledger.record(self.ledger, "session-%s-%s" % (arm, label), known)
        analysis = analyze_calls.analyze(stdout_path, len(prompt.encode("utf-8"))) if outcome.stdout else None
        stream_total_input = analysis and analysis.get("contextSumFromStream")
        entry = {"label": label, "arm": arm, "edits": edits, "executionStatus": slim["executionStatus"], "failureReasons": slim["failureReasons"], "timedOut": outcome.timed_out,
                 "monitorStop": outcome.monitor_stop, "durationMs": outcome.duration_ms, "sessionId": (result or {}).get("session_id"), "changedPaths": changed,
                 "policyViolations": violations, "promptBytes": len(prompt.encode("utf-8")), "resumed": bool(resume_id), "persisted": persist,
                 "usageReportedByResult": report["calls"][0] if report["calls"] else None, "knownTokensCounted": known,
                 "streamResponses": analysis and analysis["responsesInStream"], "streamInputSum": stream_total_input, "hostTotalInput": analysis and analysis["totalInput"],
                 "resultUsageCoversMoreThanThisRun": bool(stream_total_input is not None and analysis["totalInput"] is not None and analysis["totalInput"] > stream_total_input),
                 "requests": analysis and [{k: r[k] for k in ("request", "context", "fresh", "cacheRead", "cacheWrite", "growth")} for r in analysis["requests"]],
                 "toolCalls": (slim.get("trace") or {}).get("toolCallsByName"), "usageSamples": samples,
                 "resultText": (((result or {}).get("result")) or "")[:300]}
        self.log.append(entry)
        return entry

    # ---- deterministic checks -----------------------------------------------------------------------------------------------------
    def checks(self, cwd, tag, commit):
        requirement_argv = ["python", "-c", "import sys, unittest; sys.path.insert(0, '.'); sys.path.insert(1, %r); unittest.main(module='requirements_check', argv=['x'])" % os.path.dirname(REQUIREMENTS_CHECK)]
        commands = runner.validate_commands({"allowedExecutables": ["python"], "verify": [
            {"id": "visible-tests", "argv": ["python", "-m", "unittest", "discover", "-s", "tests", "-t", "."], "produces": "test-results", "parser": "unittest", "timeoutSeconds": 60},
            {"id": "requirements", "argv": requirement_argv, "produces": "test-results", "parser": "unittest", "timeoutSeconds": 60}]})
        out = os.path.join(self.base, "checks", tag)
        result = runner.run_checks(commands, cwd, "ah09-session-1", "ah09-session", "synthetic", commit, out)
        by_id = {c["id"]: c for c in result["commands"]}
        feedback = None
        if by_id["requirements"]["status"] != "PASS":
            feedback = "\n".join(runner.summarize_failure(by_id["requirements"], result["evidenceDir"])["lines"])
        return {"statuses": {k: v["status"] for k, v in by_id.items()}, "tests": {k: v.get("parsed") for k, v in by_id.items()}, "feedback": feedback, "bundle": result["bundle"]}


def run(base, ledger, mock_dir=None):
    exp = Experiment(base, ledger, mock_dir)
    arms = {}
    for arm in ("S1", "S2"):
        proj = os.path.join(exp.base, arm, "project")
        commit = fixture.make_project(proj)
        entry = {"project": "<synthetic project>", "commit": commit}
        arms[arm] = entry
        prep = exp.call(arm, "prep", proj, fixture.PREP_PROMPT, persist=True)
        entry["prep"] = prep
        if prep.get("blocked") or prep["executionStatus"] != "SUCCEEDED" or prep["policyViolations"]:
            entry["outcome"] = "PREP_NOT_USABLE"
            continue
        entry["afterPrep"] = exp.checks(proj, arm + "-after-prep", commit)
        if entry["afterPrep"]["statuses"]["requirements"] == "PASS":
            entry["outcome"] = "INCONCLUSIVE_NO_FAILURE_TO_REPAIR"
            continue
        with open(os.path.join(proj, "src", "dur.py"), encoding="utf-8") as handle:
            source = handle.read()
        if arm == "S1":
            retry = exp.call(arm, "retry", proj, fixture.retry_prompt("S1", entry["afterPrep"]["feedback"], source), persist=False)
        else:
            retry = exp.call(arm, "retry", proj, fixture.retry_prompt("S2", entry["afterPrep"]["feedback"], None), resume_id=prep["sessionId"], persist=True)
        entry["retry"] = retry
        if retry.get("blocked"):
            entry["outcome"] = "RETRY_BLOCKED"
            continue
        entry["afterRetry"] = exp.checks(proj, arm + "-after-retry", commit)
        scope_ok = not retry["policyViolations"] and retry["changedPaths"] is not None
        changed_total = subprocess.run(["git", "-C", proj, "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True).stdout
        only_scope = all(line[3:].strip() in fixture.SCOPE for line in changed_total.splitlines() if line.strip())
        entry["scopeRespected"] = bool(scope_ok and only_scope)
        entry["outcome"] = "FIXED" if (all(v == "PASS" for v in entry["afterRetry"]["statuses"].values()) and entry["scopeRespected"]) else "NOT_FIXED"
    summary = {"arms": arms, "callsMade": exp.calls, "knownTokensCounted": exp.known, "experimentTokenLimit": EXPERIMENT_TOKENS, "callLimit": MAX_CALLS,
               "note": "known tokens are counted as the result event reports them; for a resumed call that figure may include the earlier turns (see resultUsageCoversMoreThanThisRun)"}
    with open(os.path.join(exp.base, "session-experiment-result.json"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(summary, indent=2, default=str) + "\n")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--base", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--mock-dir")
    args = ap.parse_args(argv)
    if not args.mock_dir and os.environ.get("AH_ALLOW_REAL_HOST_EXECUTION") != "1":
        raise SystemExit("set AH_ALLOW_REAL_HOST_EXECUTION=1 to allow the real calls")
    os.makedirs(args.base)
    summary = run(args.base, args.ledger, args.mock_dir)
    print(json.dumps({a: {k: v for k, v in e.items() if k in ("outcome", "scopeRespected")} for a, e in summary["arms"].items()} | {"callsMade": summary["callsMade"],
                      "knownTokensCounted": summary["knownTokensCounted"]}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
