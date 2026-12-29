"""Codex CLI adapter (`codex exec --json`, ChatGPT login only). Flags verified against `codex exec --help` of 0.177.4."""
import subprocess

from .. import telemetry
from ..jsonutil import InputError
from . import contract as c
from . import process, redact
from .base import HostAdapter

AUTH_HINTS = ("not logged in", "please log in", "invalid api key", "unauthorized", "401", "token expired")
LIMIT_HINTS = ("usage limit", "rate limit", "rate_limit", "quota")


class CodexAdapter(HostAdapter):
    name = "codex-cli"
    real = True
    telemetry_format = "codex-jsonl"
    capabilities = {
        "nonInteractive": "SUPPORTED (codex exec)",
        "structuredOutput": "SUPPORTED (--json JSONL events; --output-schema exists but is not used)",
        "sessionId": "SUPPORTED (thread_id in thread.started)",
        "modelIdentification": "NOT IN EVENTS (model UNKNOWN unless declared elsewhere)",
        "tokenUsage": "SUPPORTED (turn.completed.usage; input includes cached is INFERRED)",
        "exitCodes": "UNDOCUMENTED beyond zero/non-zero (treated as success only with a completed turn)",
        "timeout": "NOT PROVIDED BY CLI (enforced by the adapter)",
        "cancellation": "NOT PROVIDED BY CLI (adapter kills the process tree)",
        "toolAllowlist": "NOT SUPPORTED (only --sandbox read-only|workspace-write; shell stays available) -> needs host_limited_ok",
        "configIsolation": "SUPPORTED (--ignore-user-config, --ignore-rules, --ephemeral; auth still uses CODEX_HOME)",
        "subscriptionAuth": "SUPPORTED (codex login status reports 'Logged in using ChatGPT')",
    }

    def command_prefix(self):
        if self._command_prefix:
            return list(self._command_prefix)
        found = process.resolve_executable("codex")
        return [found] if found else None

    def build_argv(self, request, workdir):
        policy = request.policy
        unsupported = []
        tools = set(policy.allow_tools)
        writes = bool({"edit", "write"} & tools)
        if "web" in tools:
            unsupported.append("WEB_TOOL_NOT_CONTROLLABLE")
        exact = ({"read", "search", "shell"} <= tools) if not writes else {"read", "search", "shell", "edit", "write"} <= tools
        if not exact and not policy.host_limited_ok:
            unsupported.append("TOOL_RESTRICTION_NOT_ENFORCEABLE")
        sandbox = "workspace-write" if writes else "read-only"
        tail = ["exec", "--json", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check",
                "--sandbox", sandbox, "-c", "approval_policy=never", "-C", request.project_root]  # never = no prompts (they are auto-rejected in exec); the sandbox is unchanged
        if request.model_preference:
            tail += ["-m", request.model_preference]
        tail.append("-")  # prompt is read from stdin
        return tail, unsupported

    def _status(self, args, env, timeout=20):
        done = subprocess.run(self.command_prefix() + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env, shell=False)
        return done.returncode, done.stdout + done.stderr

    def preflight(self, env, request):
        try:
            code, text = self._status(["--version"], env)
            version = text.strip().splitlines()[0][:60] if code == 0 and text.strip() else None
            code, text = self._status(["login", "status"], env)
        except (OSError, subprocess.SubprocessError):
            return {"ok": False, "authMethod": None, "reasons": ["AUTH_STATUS_UNAVAILABLE"], "version": None}
        low = text.lower()
        if code != 0 or "logged in" not in low:
            return {"ok": False, "authMethod": None, "reasons": ["NOT_LOGGED_IN"], "version": version}
        if "chatgpt" in low and "api key" not in low:
            return {"ok": True, "authMethod": "chatgpt", "reasons": [], "version": version}
        reasons = ["AUTH_NOT_SUBSCRIPTION"] if request.policy.require_subscription_auth else []
        return {"ok": not reasons, "authMethod": "chatgpt" if "chatgpt" in low else None, "reasons": reasons, "version": version}

    def classify(self, outcome, request):
        text = (outcome.stdout + b"\n" + outcome.stderr).decode("utf-8", errors="replace").lower()
        reasons = []
        if any(h in text for h in AUTH_HINTS):
            reasons.append("AUTH_ERROR")
        if any(h in text for h in LIMIT_HINTS):
            reasons.append("USAGE_OR_RATE_LIMIT")
        try:
            events, truncated, _ = telemetry.parse_events(outcome.stdout)
        except InputError:
            return {"status": c.INVALID_OUTPUT if outcome.exit_code == 0 else c.FAILED,
                    "reasons": reasons + (["OUTPUT_NOT_JSONL"] if outcome.exit_code == 0 else ["NONZERO_EXIT"])}
        completed = [e for e in events if e.get("type") == "turn.completed"]
        failed = [e for e in events if e.get("type") in ("turn.failed", "error")]
        started = sum(1 for e in events if e.get("type") == "turn.started")
        thread = next((e.get("thread_id") for e in events if e.get("type") == "thread.started" and isinstance(e.get("thread_id"), str)), None)
        messages = [e["item"]["text"] for e in events
                    if e.get("type") == "item.completed" and isinstance(e.get("item"), dict)
                    and e["item"].get("type") == "agent_message" and isinstance(e["item"].get("text"), str)]
        structured = {"text": redact.redact_text(messages[-1])[0][:20000] if messages else None,
                      "completedTurns": len(completed), "failedEvents": len(failed)}
        base = {"structured": structured, "session_id": thread, "model": None}
        if outcome.exit_code != 0:
            return dict(base, status=c.FAILED, reasons=reasons + ["NONZERO_EXIT"])
        if truncated:
            return dict(base, status=c.INVALID_OUTPUT, reasons=reasons + ["PARTIAL_OUTPUT"])
        if failed:
            return dict(base, status=c.FAILED, reasons=reasons + ["TURN_FAILED_OR_ERROR_EVENT"])
        if not completed or started > len(completed):
            return dict(base, status=c.INVALID_OUTPUT, reasons=reasons + ["NO_COMPLETED_TURN"])
        return dict(base, status=c.SUCCEEDED, reasons=[])
