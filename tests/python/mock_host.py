"""Mock host executable for process-level tests. Not a real Claude Code or Codex.

Usage (as the adapter's command prefix): python mock_host.py SCENARIO.json [adapter args...]
Behaviour comes from the scenario file because the adapter deliberately passes almost no environment.
"""
import json
import os
import subprocess
import sys
import time


def main():
    scenario = json.load(open(sys.argv[1], encoding="utf-8"))
    args = sys.argv[2:]
    if "--version" in args:
        print(scenario.get("version", "mock 0.0"))
        return 0
    if args[:2] == ["auth", "status"]:
        print(scenario.get("auth_status", json.dumps({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty"})))
        return scenario.get("auth_exit", 0)
    if args[:2] == ["login", "status"]:
        print(scenario.get("login_status", "Logged in using ChatGPT"))
        return scenario.get("auth_exit", 0)
    prompt = sys.stdin.buffer.read()
    if scenario.get("record_argv"):
        with open(scenario["record_argv"], "w", encoding="utf-8") as handle:
            json.dump({"argv": args, "prompt_bytes": len(prompt), "env_names": sorted(os.environ)}, handle)
    if scenario.get("grandchild_pidfile"):
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
        with open(scenario["grandchild_pidfile"], "w") as handle:
            handle.write(str(child.pid))
    for rel, content in scenario.get("write", {}).items():
        os.makedirs(os.path.dirname(rel) or ".", exist_ok=True)
        with open(rel, "w", encoding="utf-8") as handle:
            handle.write(content)
    sys.stdout.write(scenario.get("stdout", ""))
    sys.stdout.flush()
    for line in scenario.get("emit_lines", []):  # a stream that arrives gradually, like a real host working
        sys.stdout.write(line + "\n")
        sys.stdout.flush()
        time.sleep(scenario.get("emit_interval", 0.0))
    if scenario.get("stdout_repeat"):
        for _ in range(scenario["stdout_repeat"]):
            sys.stdout.write("x" * 1000 + "\n")
    sys.stderr.write(scenario.get("stderr", ""))
    sys.stderr.flush()
    if scenario.get("sleep"):
        time.sleep(scenario["sleep"])
    return scenario.get("exit", 0)


if __name__ == "__main__":
    sys.exit(main())
