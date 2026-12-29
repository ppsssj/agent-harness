"""Execution budgets. Usage is read from recorded host calls; UNKNOWN is never counted as zero.

What is enforced, exactly:
- agent calls: hard limit, checked before every call (exact).
- retries: hard limit on the controller's retry decisions (exact).
- wall time: remaining time is passed to the host call as its timeout, and no call starts after the limit.
- tokens and estimated cost: checked only *between* calls against what earlier calls reported. A single
  call can exceed the cap, the hosts offer no live usage limit, and a call whose usage is UNKNOWN makes
  the cap unverifiable (next call blocked by default).
- finer token policies (same between-calls rule, each independent of the total): output tokens, uncached input
  (fresh input plus cache writes), and a per-step token cap. Cache reads stay in the total and are never removed from it.
- prompt size: the one limit on what goes INTO a call that is exact, because the controller builds the prompt (checked before the call).
"""
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Optional

from ..jsonutil import InputError

COST_SOURCES = ("listPriceEstimate", "hostReportedEstimate")


@dataclass(frozen=True)
class Budget:
    max_agent_calls: int = 6
    max_retries: int = 1
    max_wall_seconds: float = 900
    max_tokens: Optional[int] = None
    max_cost: Optional[Decimal] = None
    cost_currency: str = "USD"
    cost_source: str = "listPriceEstimate"
    on_unknown_usage: str = "block"  # "block" or "allow" (then only call/time limits protect the run)
    max_output_tokens: Optional[int] = None
    max_uncached_input_tokens: Optional[int] = None  # fresh input + cache writes: what the cache did not already hold
    max_prompt_bytes: Optional[int] = None
    step_max_tokens: tuple = ()                      # ((step, cap), ...) for plan / implement / review
    enforce_stream_input: bool = False               # stop a Claude call once its completed responses reach the remaining token budget (input side only)

    def to_dict(self):
        return {"maxAgentCalls": self.max_agent_calls, "maxRetries": self.max_retries, "maxWallSeconds": self.max_wall_seconds,
                "maxTokens": self.max_tokens, "maxCost": None if self.max_cost is None else str(self.max_cost),
                "costCurrency": self.cost_currency, "costSource": self.cost_source, "onUnknownUsage": self.on_unknown_usage,
                "maxOutputTokens": self.max_output_tokens, "maxUncachedInputTokens": self.max_uncached_input_tokens,
                "maxPromptBytes": self.max_prompt_bytes, "stepMaxTokens": dict(self.step_max_tokens), "enforceStreamInput": self.enforce_stream_input}


def parse_budget(obj):
    if obj is None:
        obj = {}
    if not isinstance(obj, dict):
        raise InputError("budget must be an object")
    allowed = {"maxAgentCalls", "maxRetries", "maxWallSeconds", "maxTokens", "maxCost", "costCurrency", "costSource", "onUnknownUsage",
               "maxOutputTokens", "maxUncachedInputTokens", "maxPromptBytes", "stepMaxTokens", "enforceStreamInput"}
    extra = set(obj) - allowed
    if extra:
        raise InputError("unknown budget fields: %s" % sorted(extra))

    def integer(key, default, minimum):
        value = obj.get(key, default)
        if value is None:
            return None
        if type(value) is not int or value < minimum:
            raise InputError("budget.%s must be an integer >= %d" % (key, minimum))
        return value

    calls = integer("maxAgentCalls", 6, 1)
    retries = integer("maxRetries", 1, 0)
    tokens = integer("maxTokens", None, 1)
    wall = obj.get("maxWallSeconds", 900)
    if isinstance(wall, bool) or not isinstance(wall, (int, float)) or not 1 <= wall <= 86400:
        raise InputError("budget.maxWallSeconds must be between 1 and 86400")
    cost = obj.get("maxCost")
    if cost is not None:
        try:
            cost = Decimal(str(cost))
            if not cost.is_finite() or cost < 0:
                raise InvalidOperation
        except InvalidOperation:
            raise InputError("budget.maxCost must be a non-negative decimal")
    if obj.get("costSource", "listPriceEstimate") not in COST_SOURCES:
        raise InputError("budget.costSource must be one of %s" % ", ".join(COST_SOURCES))
    if obj.get("onUnknownUsage", "block") not in ("block", "allow"):
        raise InputError("budget.onUnknownUsage must be block or allow")
    if type(obj.get("enforceStreamInput", False)) is not bool:
        raise InputError("budget.enforceStreamInput must be a boolean")
    steps = obj.get("stepMaxTokens", {})
    if not isinstance(steps, dict) or any(k not in ("plan", "implement", "review") or type(v) is not int or v < 1 for k, v in steps.items()):
        raise InputError("budget.stepMaxTokens must map plan, implement or review to an integer >= 1")
    return Budget(calls, retries, float(wall), tokens, cost, str(obj.get("costCurrency", "USD")), obj.get("costSource", "listPriceEstimate"),
                  obj.get("onUnknownUsage", "block"), integer("maxOutputTokens", None, 1), integer("maxUncachedInputTokens", None, 1),
                  integer("maxPromptBytes", None, 1024), tuple(sorted(steps.items())), bool(obj.get("enforceStreamInput", False)))


def usage_from_calls(host_calls, budget):
    """Aggregate recorded host calls. Returns known sums plus how many calls had unknown usage."""
    tokens_known, tokens_unknown_calls = 0, 0
    cost_known, cost_unknown_calls = Decimal(0), 0
    parts_known = {"inputTokens": 0, "cachedInputTokens": 0, "cacheWriteTokens": 0, "outputTokens": 0}  # reporting only; the budget uses tokensKnown
    by_step = {}
    for call in host_calls:
        telemetry = call.get("telemetry")
        parts = []
        if telemetry:
            parts = [telemetry.get("totalInputTokens"), telemetry.get("outputTokens")]
        if telemetry and all(p and p.get("status") in ("MEASURED", "DERIVED") for p in parts):
            tokens_known += sum(p["value"] for p in parts)
            for key in parts_known:
                field = telemetry.get(key)
                if field and field.get("status") in ("MEASURED", "DERIVED"):
                    parts_known[key] += field["value"]
            entry = by_step.setdefault(call.get("step") or "?", {"calls": 0, "tokensKnown": 0, "unknownCalls": 0})
            entry["calls"] += 1
            entry["tokensKnown"] += sum(p["value"] for p in parts)
        else:
            tokens_unknown_calls += 1
            entry = by_step.setdefault(call.get("step") or "?", {"calls": 0, "tokensKnown": 0, "unknownCalls": 0})
            entry["calls"] += 1
            entry["unknownCalls"] += 1
        field = telemetry.get(budget.cost_source) if telemetry else None
        if field and field.get("status") in ("MEASURED", "DERIVED") and field.get("currency") == budget.cost_currency:
            cost_known += Decimal(field["value"])
        else:
            cost_unknown_calls += 1
    return {"tokensKnown": tokens_known, "tokenParts": parts_known, "byStep": by_step, "tokensUnknownCalls": tokens_unknown_calls,
            "costKnown": cost_known, "costUnknownCalls": cost_unknown_calls}


def retry_preview(budget, host_calls, step):
    """What a retry is likely to cost, for the report before it starts. NOT an enforceable limit: an estimate from the last call of the same step.

    A retry that uses a compact context costs far less than the call it repeats, so this figure must never be used to refuse a retry;
    the real limits are the between-calls budget checks and the optional stream cap.
    """
    usage = usage_from_calls(host_calls, budget)
    last = None
    for call in host_calls:
        if call.get("step") == step and call.get("telemetry"):
            tel = call["telemetry"]
            parts = [tel.get("totalInputTokens"), tel.get("outputTokens")]
            if all(p and p.get("status") in ("MEASURED", "DERIVED") for p in parts):
                last = sum(p["value"] for p in parts)
    remaining = None if budget.max_tokens is None else budget.max_tokens - usage["tokensKnown"]
    return {"tokensKnownSoFar": usage["tokensKnown"], "remainingTokens": remaining, "lastSameStepCallTokens": last, "enforceable": False,
            "mayExceedRemainingIfSameSize": bool(last is not None and remaining is not None and last > remaining),
            "unknownUsageCalls": usage["tokensUnknownCalls"], "basis": "the last call of the same step; an upper-bound guess, not a limit"}


def call_input_cap(budget, host_calls):
    """Input-side token cap for the next call, from the remaining total budget; None when not requested or when no total budget is set.

    This is a stream-monitored stop, not an exact limit: it fires after the response that crosses it has completed, it ignores output
    tokens (not reliable mid-stream), and it needs the Claude stream output. The caller still gets the between-calls checks as before.
    """
    if not budget.enforce_stream_input or budget.max_tokens is None:
        return None
    usage = usage_from_calls(host_calls, budget)
    if usage["tokensUnknownCalls"]:
        return None  # the remaining budget is unknown; the normal UNKNOWN rule applies before a call is even started
    return max(1000, budget.max_tokens - usage["tokensKnown"])


def check_before_call(budget, calls, wall_ms, host_calls, requested_timeout, step=None, prompt_bytes=None):
    """Return (reasons, timeout_for_this_call). Empty reasons means the call may start."""
    reasons = []
    if calls >= budget.max_agent_calls:
        reasons.append("CALL_BUDGET_EXHAUSTED")
    remaining = budget.max_wall_seconds - wall_ms / 1000.0
    if remaining <= 0:
        reasons.append("WALL_BUDGET_EXHAUSTED")
    usage = usage_from_calls(host_calls, budget)
    if budget.max_tokens is not None:
        if usage["tokensUnknownCalls"] and budget.on_unknown_usage == "block":
            reasons.append("TOKEN_BUDGET_UNVERIFIABLE")
        elif usage["tokensKnown"] >= budget.max_tokens:
            reasons.append("TOKEN_BUDGET_EXHAUSTED")
    parts = usage["tokenParts"]
    for cap, value, name in ((budget.max_output_tokens, parts["outputTokens"], "OUTPUT_TOKEN_BUDGET"),
                             (budget.max_uncached_input_tokens, parts["inputTokens"] + parts["cacheWriteTokens"], "UNCACHED_INPUT_BUDGET")):
        if cap is not None:
            if usage["tokensUnknownCalls"] and budget.on_unknown_usage == "block":
                reasons.append(name + "_UNVERIFIABLE")
            elif value >= cap:
                reasons.append(name + "_EXHAUSTED")
    caps = dict(budget.step_max_tokens)
    if step in caps:
        entry = usage["byStep"].get(step, {"tokensKnown": 0, "unknownCalls": 0})
        if entry["unknownCalls"] and budget.on_unknown_usage == "block":
            reasons.append("STEP_TOKEN_BUDGET_UNVERIFIABLE")
        elif entry["tokensKnown"] >= caps[step]:
            reasons.append("STEP_TOKEN_BUDGET_EXHAUSTED")
    if budget.max_prompt_bytes is not None and prompt_bytes is not None and prompt_bytes > budget.max_prompt_bytes:
        reasons.append("PROMPT_TOO_LARGE")
    if budget.max_cost is not None:
        if usage["costUnknownCalls"] and budget.on_unknown_usage == "block":
            reasons.append("COST_BUDGET_UNVERIFIABLE")
        elif usage["costKnown"] >= budget.max_cost:
            reasons.append("COST_BUDGET_EXHAUSTED")
    return reasons, max(1.0, min(float(requested_timeout), remaining)) if remaining > 0 else 0.0


def retry_allowed(budget, retries_so_far):
    return retries_so_far < budget.max_retries


# Failure causes that must not be retried automatically: another call cannot fix them or could make them worse.
NON_RETRIABLE = ("STREAM_INPUT_TOKEN_CAP", "AUTH_ERROR", "USAGE_OR_RATE_LIMIT", "APPROVAL_REQUIRED", "API_KEY_EXECUTION_FORBIDDEN", "AUTH_NOT_SUBSCRIPTION",
                 "NOT_LOGGED_IN", "USER_HOOKS_PRESENT", "WRITE_OUTSIDE_SCOPE", "READ_ONLY_VIOLATION", "DUPLICATE_EXECUTION",
                 "FORBIDDEN_FLAG_IN_ARGV", "UNSAFE_CHARACTERS_FOR_BATCH_SHIM", "TREE_TOO_LARGE_TO_SNAPSHOT")
RETRIABLE_STATUSES = ("FAILED", "INVALID_OUTPUT", "TIMED_OUT")


def host_failure_retriable(host_result):
    """A failed host call may be retried only if its status and every reason say another attempt could help."""
    if host_result.get("executionStatus") not in RETRIABLE_STATUSES:
        return False
    reasons = set(host_result.get("failureReasons", [])) | set(host_result.get("policyViolations", []))
    return not (reasons & set(NON_RETRIABLE))
