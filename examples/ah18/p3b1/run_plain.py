#!/usr/bin/env python3
"""Conditions A and A+: plain Claude Code (`claude -p`) with a shell, the same prompt, model and token cap as the harness conditions. No harness engine.

  run_plain.py --worktree DIR --prompt-file F --out DIR [--gate] [--cap 300000] [--timeout 1800] [--model claude-sonnet-5-5]

A+ adds one Stop hook (gate.py): the four repository checks and the scope check, at most AH_GATE_MAX (2) continuations.
The shell is the host's PowerShell tool. Host flags mirror the harness adapter (`--setting-sources user`, `--strict-mcp-config`, `--disable-slash-commands`, `--no-session-persistence`, stream-json) except the
tool set: Bash, Read, Edit, Write, Grep, Glob. The input-side token cap is enforced from outside by the same stream monitor the harness uses (completed mode):
the host itself cannot cap a call. Subscription authentication only; an API key in the environment is refused.
"""
import argparse
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "tools"))
from agent_harness.hosts import process, stream_usage  # noqa: E402

TOOLS = "PowerShell,Read,Edit,Write,Grep,Glob"  # this Windows host offers PowerShell, not Bash (found in AH-18: a requested Bash is silently dropped)


def build_argv(model, gate_settings=None):
    argv = ["-p", "--output-format", "stream-json", "--verbose", "--tools", TOOLS, "--allowedTools", TOOLS, "--no-session-persistence",
            "--setting-sources", "user", "--strict-mcp-config", "--disable-slash-commands", "--permission-mode", "acceptEdits", "--model", model]
    if gate_settings:
        argv += ["--settings", gate_settings]
    return argv


def gate_settings(path):
    command = "python " + os.path.join(HERE, "gate.py").replace(chr(92), "/")  # no quotes: works in cmd, PowerShell and bash when the path has no spaces
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump({"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command}]}]}}, handle, indent=1)
    return path


def final_usage(data):
    last = None
    for line in data.decode("utf-8", "replace").splitlines():
        if line.startswith("{") and '"type":"result"' in line.replace(" ", ""):
            try:
                last = json.loads(line)
            except ValueError:
                pass
    return last


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--worktree", required=True)
    p.add_argument("--prompt-file", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--gate", action="store_true")
    p.add_argument("--cap", type=int, default=300000)
    p.add_argument("--timeout", type=float, default=1800)
    p.add_argument("--model", default="claude-sonnet-5-5")
    a = p.parse_args(argv)
    env = dict(os.environ)
    if env.get("ANTHROPIC_API_KEY") or env.get("ANTHROPIC_AUTH_TOKEN"):
        sys.exit("refused: API credentials in the environment (subscription authentication only)")
    claude = process.resolve_executable("claude")
    if not claude:
        sys.exit("claude not found")
    os.makedirs(a.out, exist_ok=False)
    settings = gate_settings(os.path.join(a.out, "gate-settings.json")) if a.gate else None
    if a.gate:
        env["AH_GATE_STATE"] = os.path.join(a.out, "gate-count.txt")
        env["AH_GATE_MAX"] = "2"
    with open(a.prompt_file, "rb") as handle:
        prompt = handle.read()
    stdout, stderr = os.path.join(a.out, "stdout.log"), os.path.join(a.out, "stderr.log")
    outcome = process.run_process([claude] + build_argv(a.model, settings), a.worktree, env, prompt, a.timeout, stdout, stderr, 256 * 1024 * 1024,
                                  monitor=stream_usage.make_input_cap_monitor(a.cap))
    with open(stdout, "rb") as handle:
        data = handle.read()
    observed, responses = stream_usage.input_side_tokens(data)
    summary = {"condition": "A+" if a.gate else "A", "exitCode": outcome.exit_code, "timedOut": outcome.timed_out, "monitorStop": outcome.monitor_stop,
               "durationMs": outcome.duration_ms, "observedInputSideTokens": observed, "responses": responses, "cap": a.cap,
               "result": final_usage(data)}
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8") as handle:
        json.dump(summary, handle, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != "result"}))
    return 0 if outcome.exit_code == 0 and not outcome.monitor_stop else 1


if __name__ == "__main__":
    sys.exit(main())
