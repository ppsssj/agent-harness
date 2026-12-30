"""Claude Code adapter (`claude -p`, subscription login only). Flags verified against `claude --help` of 2.1.330."""
import json
import os
import pathlib
import subprocess

from .. import telemetry
from ..jsonutil import InputError
from . import contract as c
from . import process, redact
from .base import HostAdapter

TOOL_MAP = {
    "read": ("Read",), "search": ("Grep", "Glob"), "edit": ("Edit",), "write": ("Write",),
    "shell": ("Bash",), "web": ("WebFetch", "WebSearch"),
}
AUTH_HINTS = ("not logged in", "please run /login", "invalid api key", "oauth token has expired", "authentication_error", "unauthorized")
LIMIT_HINTS = ("usage limit", "rate limit", "rate_limit", "overloaded")


def claude_tools(allow_tools):
    names = []
    for tool in allow_tools:
        names.extend(TOOL_MAP[tool])
    return ",".join(names)


class ClaudeCodeAdapter(HostAdapter):
    name = "claude-code"
    real = True
    telemetry_format = "claude-json"
    capabilities = {
        "nonInteractive": "SUPPORTED (-p/--print)",
        "structuredOutput": "SUPPORTED (--output-format json|stream-json)",
        "sessionId": "SUPPORTED (session_id in the result event)",
        "modelIdentification": "PARTIAL (modelUsage keys in the result event; absent => UNKNOWN)",
        "tokenUsage": "SUPPORTED (usage and modelUsage; semantics documented)",
        "exitCodes": "SUPPORTED (0 success; error details are in the result event)",
        "timeout": "NOT PROVIDED BY CLI (enforced by the adapter)",
        "cancellation": "NOT PROVIDED BY CLI (adapter kills the process tree)",
        "toolAllowlist": "SUPPORTED (--tools, --allowedTools, --permission-prompts none)",
        "configIsolation": "PARTIAL (--setting-sources user, --strict-mcp-config, --disable-slash-commands; user-level hooks are checked, not disabled)",
        "subscriptionAuth": "SUPPORTED (claude auth status --json -> authMethod claude.ai); --bare is API-key only and is never used",
    }

    def command_prefix(self):
        if self._command_prefix:
            return list(self._command_prefix)
        found = process.resolve_executable("claude")
        return [found] if found else None

    def monitor_for(self, request):
        cap = request.policy.max_input_tokens_per_call
        if cap is None or not getattr(self, "stream", False):
            return None  # the json output has no per-response usage until the call ends
        from . import stream_usage
        if request.policy.stream_stop_mode == "predicted":
            return stream_usage.make_predictive_cap_monitor(cap)
        return stream_usage.make_input_cap_monitor(cap)

    def build_argv(self, request, workdir):
        policy = request.policy
        # `--tools` is variadic: keep it (and its possibly empty value) away from the end of argv.
        output = ["stream-json", "--verbose"] if getattr(self, "stream", False) else ["json"]  # same result event; stream adds per-turn data for trace.py
        tail = ["-p", "--output-format", *output, "--tools", claude_tools(policy.allow_tools), "--no-session-persistence",
                "--setting-sources", "user", "--strict-mcp-config", "--disable-slash-commands", "--permission-prompts", "none"]
        if policy.allow_tools:
            tail += ["--allowedTools", claude_tools(policy.allow_tools)]
        if {"edit", "write"} & set(policy.allow_tools):
            tail += ["--permission-mode", "acceptEdits"]
        if request.model_preference:
            tail += ["--model", request.model_preference]
        return tail, []

    def _status(self, args, env, timeout=20):
        done = subprocess.run(self.command_prefix() + args, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=env, cwd=os.path.expanduser("~") if os.name != "nt" else None, shell=False)
        return done.returncode, done.stdout, done.stderr

    def preflight(self, env, request):
        reasons, method, version = [], None, None
        try:
            code, out, _ = self._status(["--version"], env)
            version = out.strip().splitlines()[0][:60] if code == 0 and out.strip() else None
            code, out, _ = self._status(["auth", "status", "--json"], env)
            info = json.loads(out) if code == 0 else {}
        except (OSError, subprocess.SubprocessError, ValueError):
            return {"ok": False, "authMethod": None, "reasons": ["AUTH_STATUS_UNAVAILABLE"], "version": version}
        if not isinstance(info, dict) or info.get("loggedIn") is not True:
            reasons.append("NOT_LOGGED_IN")
        else:
            method = info.get("authMethod")
            if request.policy.require_subscription_auth and (method != "claude.ai" or info.get("apiProvider") not in (None, "firstParty")):
                reasons.append("AUTH_NOT_SUBSCRIPTION")
        if not request.policy.accept_user_extensions:
            config_dir = env.get("CLAUDE_CONFIG_DIR") or str(pathlib.Path.home() / ".claude")
            try:
                settings = json.loads(pathlib.Path(config_dir, "settings.json").read_text(encoding="utf-8"))
                if isinstance(settings, dict) and settings.get("hooks"):
                    reasons.append("USER_HOOKS_PRESENT")  # user-level hooks still load with --setting-sources user
            except FileNotFoundError:
                pass
            except (OSError, ValueError):
                reasons.append("USER_SETTINGS_UNREADABLE")
        return {"ok": not reasons, "authMethod": method, "reasons": reasons, "version": version}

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
                    "reasons": reasons + (["OUTPUT_NOT_JSON"] if outcome.exit_code == 0 else ["NONZERO_EXIT"])}
        results = [e for e in events if e.get("type") == "result"]
        if outcome.exit_code != 0:
            return {"status": c.FAILED, "reasons": reasons + ["NONZERO_EXIT"], "structured": self._structured(results)}
        if truncated:
            return {"status": c.INVALID_OUTPUT, "reasons": reasons + ["PARTIAL_OUTPUT"]}
        if not results:
            return {"status": c.INVALID_OUTPUT, "reasons": reasons + ["NO_RESULT_EVENT"]}
        last = results[-1]
        structured = self._structured(results)
        models = list(last["modelUsage"]) if isinstance(last.get("modelUsage"), dict) else []
        base = {"structured": structured, "session_id": last.get("session_id") if isinstance(last.get("session_id"), str) else None,
                "model": models[0] if len(models) == 1 else None}
        if last.get("is_error") is not False:  # True, missing, or non-boolean are all treated as not successful
            return dict(base, status=c.FAILED, reasons=reasons + ["RESULT_IS_ERROR" if last.get("is_error") is True else "RESULT_IS_ERROR_MISSING"])
        return dict(base, status=c.SUCCEEDED, reasons=[])

    @staticmethod
    def _structured(results):
        if not results:
            return None
        last = results[-1]
        text = last.get("result") if isinstance(last.get("result"), str) else None
        return {"text": redact.redact_text(text)[0][:20000] if text is not None else None,
                "isError": last.get("is_error"), "subtype": last.get("subtype") if isinstance(last.get("subtype"), str) else None,
                "resultEvents": len(results)}
