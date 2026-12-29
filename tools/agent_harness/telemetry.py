"""Normalize Claude Code and Codex CLI usage output into ah.telemetry.v1 records.

Standard library only. Never invents values: anything not in the source is UNKNOWN.
"""
import hashlib
import re
from datetime import date
from decimal import Decimal, InvalidOperation

from . import jsonutil
from .jsonutil import InputError, dec_str, is_int, is_number, to_decimal

RECORD_VERSION = "ah.telemetry.v1"
SUMMARY_VERSION = "ah.telemetry-summary.v1"
PRICE_VERSION = "ah.price-table.v1"
STATUSES = ("MEASURED", "DERIVED", "UNKNOWN", "NOT_APPLICABLE")
KNOWN = ("MEASURED", "DERIVED", "NOT_APPLICABLE")
EXECUTION_MODES = ("subscription-cli", "api-key-cli", "unknown")
SCOPES = ("whole_tree", "main_loop_only", "single_turn", "unknown")
TOKEN_FIELDS = ("inputTokens", "outputTokens", "cachedInputTokens", "cacheWriteTokens", "reasoningTokens", "totalInputTokens")
COUNT_FIELDS = TOKEN_FIELDS + ("requestCount", "retryCount", "durationMs")
COST_FIELDS = ("billedCost", "listPriceEstimate", "hostReportedEstimate", "subscriptionUsage")
ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")
MAX_INPUT_BYTES = 64 * 1024 * 1024


# ----------------------------------------------------------------- value objects
def known(value, status="MEASURED"):
    return {"status": status, "value": value}


def unknown(reason):
    return {"status": "UNKNOWN", "value": None, "reason": reason}


def _nonneg_int(value, where):
    if not is_int(value) or value < 0:
        raise InputError("%s must be a non-negative integer, got %r" % (where, value))
    return value


def _nonneg_decimal(value, where):
    if not is_number(value) or to_decimal(value) < 0:
        raise InputError("%s must be a non-negative number, got %r" % (where, value))
    return to_decimal(value)


# ------------------------------------------------------------------ price table
def load_price_table(obj):
    if not isinstance(obj, dict):
        raise InputError("price table must be an object")
    allowed = {"schemaVersion", "id", "version", "currency", "source", "effectiveFrom", "effectiveTo", "unit", "synthetic", "models"}
    required = {"schemaVersion", "id", "version", "currency", "source", "effectiveFrom", "unit", "synthetic", "models"}
    missing = required - set(obj)
    extra = set(obj) - allowed
    if missing or extra:
        raise InputError("price table fields: missing %s, unknown %s" % (sorted(missing), sorted(extra)))
    if obj["schemaVersion"] != PRICE_VERSION:
        raise InputError("price table schemaVersion must be '%s'" % PRICE_VERSION)
    if obj["unit"] != "per_million_tokens":
        raise InputError("price table unit must be 'per_million_tokens'")
    for key in ("id", "version", "currency", "source"):
        if not isinstance(obj[key], str) or not obj[key]:
            raise InputError("price table '%s' must be a non-empty string" % key)
    if type(obj["synthetic"]) is not bool:
        raise InputError("price table 'synthetic' must be a boolean")
    try:
        effective_from = date.fromisoformat(obj["effectiveFrom"])
        effective_to = date.fromisoformat(obj["effectiveTo"]) if obj.get("effectiveTo") else None
    except (ValueError, TypeError):
        raise InputError("price table dates must be YYYY-MM-DD")
    models = {}
    if not isinstance(obj["models"], dict) or not obj["models"]:
        raise InputError("price table 'models' must be a non-empty object")
    for name, entry in obj["models"].items():
        if not isinstance(entry, dict):
            raise InputError("price entry for '%s' must be an object" % name)
        extra = set(entry) - {"input", "output", "cacheRead", "cacheWrite", "reasoningBilledAs"}
        if extra:
            raise InputError("price entry for '%s' has unknown fields %s" % (name, sorted(extra)))
        parsed = {}
        for cls in ("input", "output", "cacheRead", "cacheWrite"):
            if cls not in entry:
                continue
            if entry[cls] is None:
                if cls in ("input", "output"):
                    raise InputError("price entry for '%s': '%s' is required" % (name, cls))
                parsed[cls] = None
            else:
                try:
                    price = Decimal(entry[cls]) if isinstance(entry[cls], str) else None
                except InvalidOperation:
                    price = None
                if price is None or not price.is_finite() or price < 0:
                    raise InputError("price entry for '%s': '%s' must be a non-negative decimal string" % (name, cls))
                parsed[cls] = price
        if "input" not in parsed or "output" not in parsed:
            raise InputError("price entry for '%s' needs input and output prices" % name)
        if entry.get("reasoningBilledAs", "included_in_output") != "included_in_output":
            raise InputError("price entry for '%s': reasoningBilledAs must be 'included_in_output' when set" % name)
        parsed["reasoningDeclared"] = entry.get("reasoningBilledAs") == "included_in_output"
        models[name] = parsed
    return {
        "id": obj["id"], "version": obj["version"], "currency": obj["currency"], "source": obj["source"],
        "from": effective_from, "to": effective_to, "synthetic": obj["synthetic"], "models": models,
    }


def _estimate(table, model_tokens, observed_at):
    """model_tokens: list of (model, {class: field-object}). Returns a cost field object."""
    if table is None:
        return unknown("NO_PRICE_TABLE")
    if observed_at is not None and (observed_at < table["from"] or (table["to"] and observed_at > table["to"])):
        return unknown("PRICE_TABLE_NOT_EFFECTIVE")
    if not model_tokens:
        return unknown("MODEL_UNKNOWN")
    total = Decimal(0)
    for model, tokens in model_tokens:
        prices = table["models"].get(model)
        if prices is None:
            return unknown("MODEL_NOT_IN_PRICE_TABLE")
        for cls, field in (("input", "inputTokens"), ("output", "outputTokens"), ("cacheRead", "cachedInputTokens"), ("cacheWrite", "cacheWriteTokens")):
            count = tokens[field]
            if cls in prices and prices[cls] is None:
                continue  # explicitly not applicable for this model
            if count["status"] == "UNKNOWN":
                return unknown("TOKEN_COUNT_UNKNOWN:%s" % field)
            if cls not in prices:
                if count["value"] == 0:
                    continue
                return unknown("NO_PRICE_FOR_TOKEN_CLASS:%s" % cls)
            total += Decimal(count["value"]) * prices[cls] / Decimal(1_000_000)
        reasoning = tokens["reasoningTokens"]
        if not prices["reasoningDeclared"] and (reasoning["status"] == "UNKNOWN" or reasoning["value"] != 0):
            return unknown("REASONING_BILLING_UNDECLARED")
    out = known(dec_str(total), "DERIVED")
    out.update({"currency": table["currency"], "basis": "PRICE_TABLE", "priceTableId": table["id"],
                "priceTableVersion": table["version"], "priceTableSynthetic": table["synthetic"]})
    return out


# --------------------------------------------------------------------- parsing
def parse_events(data):
    """Return (events, truncated, duplicates_ignored)."""
    if len(data) > MAX_INPUT_BYTES:
        raise InputError("input larger than %d bytes" % MAX_INPUT_BYTES)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputError("input is not valid UTF-8: %s" % exc)
    events, truncated = None, False
    stripped = text.strip()
    if not stripped:
        return [], False, 0
    try:
        whole = jsonutil.loads(stripped)
        events = [whole] if isinstance(whole, dict) else whole
    except InputError:
        events = None
    if events is None:
        events = []
        lines = [ln for ln in text.splitlines() if ln.strip()]
        for number, line in enumerate(lines, 1):
            try:
                events.append(jsonutil.loads(line))
            except InputError as exc:
                if number == len(lines) and isinstance(exc, jsonutil.JsonSyntaxError):
                    truncated = True
                else:
                    raise InputError("line %d is not valid JSON: %s" % (number, exc))
    if not isinstance(events, list) or any(not isinstance(e, dict) for e in events):
        raise InputError("expected a JSON object, an array of objects, or JSON Lines of objects")
    seen, unique, duplicates = set(), [], 0
    for event in events:
        ident = next((event[k] for k in ("uuid", "event_id", "id") if isinstance(event.get(k), str)), None)
        if ident is not None:
            key = (event.get("type"), ident)
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
        unique.append(event)
    return unique, truncated, duplicates


def detect_format(events):
    for event in events:
        etype = event.get("type")
        if etype == "result" or "total_cost_usd" in event:
            return "claude-json"
        if isinstance(etype, str) and etype.startswith(("thread.", "turn.")):
            return "codex-jsonl"
    raise InputError("cannot detect format; pass --format claude-json or codex-jsonl")


def _blank_tokens(reason):
    return {f: unknown(reason) for f in TOKEN_FIELDS}


def _finish_tokens(tokens):
    """Fill totalInputTokens without double counting cache classes."""
    parts = [tokens["inputTokens"], tokens["cachedInputTokens"], tokens["cacheWriteTokens"]]
    if all(p["status"] in KNOWN for p in parts):
        tokens["totalInputTokens"] = known(sum(p["value"] or 0 for p in parts), "DERIVED")
    else:
        tokens["totalInputTokens"] = unknown("COMPONENT_UNKNOWN")
    return tokens


def _claude(events, truncated):
    results = [e for e in events if e.get("type") == "result"]
    warnings = []
    info = {"models": [], "model_tokens": [], "scope": "unknown", "accumulation": "NONE", "complete": False,
            "duration": unknown("SOURCE_INCOMPLETE"), "host_estimate": unknown("SOURCE_INCOMPLETE"), "extra": {}}
    tokens = _blank_tokens("SOURCE_INCOMPLETE")
    if not results:
        warnings.append("NO_RESULT_EVENT")
        return tokens, info, warnings
    info["complete"] = True
    costs = []
    for r in results:
        if "total_cost_usd" in r and r["total_cost_usd"] is not None:
            costs.append(_nonneg_decimal(r["total_cost_usd"], "total_cost_usd"))
    if costs:
        cost = max(costs)  # running total; never summed across result events
        info["host_estimate"] = {"status": "MEASURED", "value": dec_str(cost), "currency": "USD", "basis": "HOST_CLIENT_ESTIMATE"}
    else:
        info["host_estimate"] = unknown("NOT_REPORTED_BY_SOURCE")
    with_models = [r for r in results if isinstance(r.get("modelUsage"), dict) and r["modelUsage"]]
    names = {"inputTokens": "inputTokens", "outputTokens": "outputTokens", "cachedInputTokens": "cacheReadInputTokens", "cacheWriteTokens": "cacheCreationInputTokens"}
    if with_models:
        usage = with_models[-1]["modelUsage"]
        info["scope"], info["accumulation"] = "whole_tree", "LAST_RESULT_RUNNING_TOTAL"
        tokens = {f: known(0) for f in names}
        tokens["reasoningTokens"] = known(0)  # modelUsage.<model>.thinkingTokens, observed in a real run (Claude Code 2.1.330)
        for model, entry in usage.items():
            if not isinstance(entry, dict):
                raise InputError("modelUsage['%s'] must be an object" % model)
            per_model = {}
            for field, key in names.items():
                if key in entry:
                    value = _nonneg_int(entry[key], "modelUsage[%s].%s" % (model, key))
                    per_model[field] = known(value)
                    if tokens[field]["status"] != "UNKNOWN":
                        tokens[field] = known(tokens[field]["value"] + value)
                else:
                    per_model[field] = unknown("NOT_REPORTED_BY_SOURCE")
                    tokens[field] = unknown("NOT_REPORTED_BY_SOURCE")
            if "thinkingTokens" in entry:
                thinking = _nonneg_int(entry["thinkingTokens"], "modelUsage[%s].thinkingTokens" % model)
                per_model["reasoningTokens"] = known(thinking)
                if tokens["reasoningTokens"]["status"] != "UNKNOWN":
                    tokens["reasoningTokens"] = known(tokens["reasoningTokens"]["value"] + thinking)
            else:
                per_model["reasoningTokens"] = unknown("NOT_REPORTED_SEPARATELY")
                tokens["reasoningTokens"] = unknown("NOT_REPORTED_SEPARATELY")
            info["models"].append(model)
            info["model_tokens"].append((model, per_model))
        run_usage = with_models[-1].get("usage")  # the result's own per-run figures; modelUsage covers the whole conversation when a session was resumed
        keys = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
        if isinstance(run_usage, dict) and all(is_int(run_usage.get(k)) for k in keys) and all(tokens[f]["status"] != "UNKNOWN" for f in ("inputTokens", "cachedInputTokens", "cacheWriteTokens")):
            run_total = sum(run_usage[k] for k in keys)
            model_total = tokens["inputTokens"]["value"] + tokens["cachedInputTokens"]["value"] + tokens["cacheWriteTokens"]["value"]
            sources = {"modelUsageInputTokens": model_total, "runUsageInputTokens": run_total, "agree": model_total == run_total}
            if is_int(run_usage.get("output_tokens")) and tokens["outputTokens"]["status"] != "UNKNOWN":
                sources["modelUsageOutputTokens"], sources["runUsageOutputTokens"] = tokens["outputTokens"]["value"], run_usage["output_tokens"]
                sources["agree"] = sources["agree"] and sources["modelUsageOutputTokens"] == sources["runUsageOutputTokens"]
            if not sources["agree"]:
                info["usage_sources"] = sources  # both figures are kept, neither is corrected into the other; recorded only on a disagreement so every agreeing result keeps its exact earlier shape
            if model_total > run_total:  # a resumed session (earlier turns included) or sub-agent usage: this call may be counted too high; the values are not changed
                warnings.append("MODEL_USAGE_EXCEEDS_RUN_USAGE")
            elif model_total < run_total:
                warnings.append("MODEL_USAGE_BELOW_RUN_USAGE")
    else:
        info["scope"], info["accumulation"] = "main_loop_only", "SUMMED_PER_TURN_USAGE"
        warnings.append("MODEL_USAGE_ABSENT_SUBAGENT_TOKENS_EXCLUDED")
        keys = {"inputTokens": "input_tokens", "outputTokens": "output_tokens", "cachedInputTokens": "cache_read_input_tokens", "cacheWriteTokens": "cache_creation_input_tokens"}
        tokens = {}
        for field, key in keys.items():
            values = [r["usage"][key] for r in results if isinstance(r.get("usage"), dict) and key in r["usage"]]
            if len(values) == len(results):
                tokens[field] = known(sum(_nonneg_int(v, "usage." + key) for v in values))
            else:
                tokens[field] = unknown("NOT_REPORTED_BY_SOURCE")
        tokens["reasoningTokens"] = unknown("NOT_REPORTED_SEPARATELY")
    if len(results) == 1 and is_number(results[0].get("duration_ms")):
        info["duration"] = known(int(_nonneg_decimal(results[0]["duration_ms"], "duration_ms")))
    else:
        info["duration"] = unknown("NOT_REPORTED_BY_SOURCE" if len(results) == 1 else "AMBIGUOUS_MULTIPLE_RESULTS")
    last = results[-1]
    info["extra"] = {"sourceOutcome": "error" if last.get("is_error") is True else "success" if last.get("is_error") is False else "unknown",
                     "turnCount": known(int(last["num_turns"])) if is_int(last.get("num_turns")) else unknown("NOT_REPORTED_BY_SOURCE"),
                     "resultEvents": len(results)}
    if info.get("usage_sources"):
        info["extra"]["usageSources"] = info["usage_sources"]
    if len(results) > 1:
        warnings.append("MULTIPLE_RESULT_EVENTS_LAST_TOTAL_USED")
    return _finish_tokens(tokens), info, warnings


def _codex(events, truncated, usage_mode):
    warnings = []
    started = sum(1 for e in events if e.get("type") == "turn.started")
    completed = [e for e in events if e.get("type") == "turn.completed"]
    failed = [e for e in events if e.get("type") in ("turn.failed", "error")]
    info = {"models": [], "model_tokens": [], "scope": "unknown", "accumulation": "NONE", "complete": False,
            "duration": unknown("NOT_REPORTED_BY_SOURCE"), "host_estimate": unknown("NOT_REPORTED_BY_SOURCE"), "extra": {}}
    thread = next((e.get("thread_id") for e in events if e.get("type") == "thread.started" and isinstance(e.get("thread_id"), str)), None)
    info["extra"] = {"threadId": thread, "turnCount": known(len(completed)) if completed else unknown("SOURCE_INCOMPLETE")}
    complete = bool(completed) and not failed and not truncated and started <= len(completed)
    if failed:
        warnings.append("TURN_FAILED_OR_ERROR_EVENT")
    if truncated:
        warnings.append("TRUNCATED_FINAL_LINE")
    if not completed:
        warnings.append("NO_TURN_COMPLETED_EVENT")
    if not complete:
        if completed and started > len(completed):
            warnings.append("STARTED_TURN_WITHOUT_COMPLETION")
        return _blank_tokens("SOURCE_INCOMPLETE"), info, warnings
    info["complete"] = True
    keys = {"inputTokens": "input_tokens", "cachedInputTokens": "cached_input_tokens", "outputTokens": "output_tokens", "reasoningTokens": "reasoning_output_tokens",
            "cacheWriteTokens": "cache_write_input_tokens"}  # the last key was seen in a real run, not in the documented example
    usages = []
    for e in completed:
        usage = e.get("usage")
        if not isinstance(usage, dict):
            usages.append({})
            continue
        usages.append({k: _nonneg_int(usage[k], "usage." + k) for k in keys.values() if k in usage})
    if usage_mode == "cumulative":
        chosen = [usages[-1]]
        for key in keys.values():
            series = [u[key] for u in usages if key in u]
            if series != sorted(series):
                warnings.append("CUMULATIVE_USAGE_DECREASED:%s" % key)
                chosen = None
                break
        info["accumulation"] = "LAST_EVENT_CUMULATIVE_ASSUMED"
    else:
        chosen = usages
        info["accumulation"] = "SUMMED_INCREMENTAL_ASSUMED"
    raw = {}
    for field, key in keys.items():
        if chosen is None:
            raw[field] = unknown("CUMULATIVE_USAGE_DECREASED")
        elif all(key in u for u in chosen):
            raw[field] = known(sum(u[key] for u in chosen))
        else:
            raw[field] = unknown("NOT_REPORTED_BY_SOURCE")
    tokens = {"outputTokens": raw["outputTokens"], "reasoningTokens": raw["reasoningTokens"], "cachedInputTokens": raw["cachedInputTokens"],
              "cacheWriteTokens": raw["cacheWriteTokens"]}
    if raw["cacheWriteTokens"]["status"] == "MEASURED" and raw["cacheWriteTokens"]["value"] > 0:
        warnings.append("CODEX_CACHE_WRITE_RELATION_TO_INPUT_UNKNOWN")
    # Codex input_tokens is inferred to include cached tokens; store uncached input.
    if raw["inputTokens"]["status"] == "UNKNOWN":
        tokens["inputTokens"] = raw["inputTokens"]
    elif raw["cachedInputTokens"]["status"] == "UNKNOWN":
        tokens["inputTokens"] = unknown("CACHED_INPUT_UNKNOWN_CANNOT_SPLIT")
    else:
        pairs = chosen if chosen is not None else []
        if any(u["cached_input_tokens"] > u["input_tokens"] for u in pairs):
            tokens["inputTokens"] = unknown("SEMANTICS_CONTRADICTED")
            tokens["cachedInputTokens"] = unknown("SEMANTICS_CONTRADICTED")
            warnings.append("CACHED_INPUT_EXCEEDS_INPUT")
        else:
            tokens["inputTokens"] = known(raw["inputTokens"]["value"] - raw["cachedInputTokens"]["value"], "DERIVED")
    info["scope"] = "single_turn" if len(completed) == 1 else "unknown"
    warnings.append("CODEX_INPUT_INCLUDES_CACHED_IS_INFERRED")
    # Total input is the source's own input_tokens (already includes cached): no re-adding of cache classes.
    if tokens["inputTokens"].get("reason") == "SEMANTICS_CONTRADICTED":
        tokens["totalInputTokens"] = unknown("SEMANTICS_CONTRADICTED")
    else:
        tokens["totalInputTokens"] = raw["inputTokens"]
    return tokens, info, warnings


def normalize(data, fmt="auto", run_id=None, agent_role=None, execution_mode="unknown",
              price_table=None, observed_at=None, codex_usage="incremental"):
    if execution_mode not in EXECUTION_MODES:
        raise InputError("executionMode must be one of %s" % ", ".join(EXECUTION_MODES))
    if codex_usage not in ("incremental", "cumulative"):
        raise InputError("codex usage mode must be incremental or cumulative")
    for label, value in (("runId", run_id), ("agentRole", agent_role)):
        if value is not None and not ID_RE.match(value):
            raise InputError("%s must match %s" % (label, ID_RE.pattern))
    events, truncated, duplicates = parse_events(data)
    if fmt == "auto":
        fmt = detect_format(events)
    if fmt not in ("claude-json", "codex-jsonl"):
        raise InputError("unsupported format '%s'" % fmt)
    if fmt == "claude-json":
        tokens, info, warnings = _claude(events, truncated)
        provider, host = "anthropic", "claude-code"
        if truncated:
            warnings.append("TRUNCATED_FINAL_LINE")
    else:
        tokens, info, warnings = _codex(events, truncated, codex_usage)
        provider, host = "openai", "codex-cli"
    if duplicates:
        warnings.append("DUPLICATE_EVENTS_IGNORED:%d" % duplicates)
    models = info["models"]
    if len(models) == 1:
        model = known(models[0])
    elif models:
        model = unknown("MULTIPLE_MODELS")
    else:
        model = unknown("NOT_REPORTED_BY_SOURCE" if info["complete"] else "SOURCE_INCOMPLETE")
    if price_table is not None and observed_at is None:
        warnings.append("OBSERVED_AT_NOT_SUPPLIED_PRICE_DATE_NOT_CHECKED")
    estimate = _estimate(price_table, info["model_tokens"], observed_at)
    if estimate["status"] == "UNKNOWN" and not info["complete"]:
        estimate = unknown("SOURCE_INCOMPLETE")
    record = {
        "schemaVersion": RECORD_VERSION,
        "recordId": hashlib.sha256(fmt.encode() + b"\n" + data).hexdigest(),
        "provider": provider, "host": host,
        "model": model, "models": models,
        "executionMode": execution_mode,
        "runId": known(run_id) if run_id else unknown("NOT_SUPPLIED"),
        "agentRole": known(agent_role) if agent_role else unknown("NOT_SUPPLIED"),
        "usageScope": info["scope"], "accumulation": info["accumulation"],
        "completeness": "COMPLETE" if info["complete"] else "INCOMPLETE",
        "inputTokens": tokens["inputTokens"], "outputTokens": tokens["outputTokens"],
        "cachedInputTokens": tokens["cachedInputTokens"], "cacheWriteTokens": tokens["cacheWriteTokens"],
        "reasoningTokens": tokens["reasoningTokens"], "totalInputTokens": tokens["totalInputTokens"],
        "requestCount": unknown("NOT_REPORTED_BY_SOURCE"),
        "retryCount": unknown("NOT_REPORTED_BY_SOURCE"),
        "durationMs": info["duration"],
        "billedCost": unknown("NOT_OBSERVABLE_FROM_CLI_OUTPUT"),
        "listPriceEstimate": estimate,
        "hostReportedEstimate": info["host_estimate"],
        "subscriptionUsage": unknown("NOT_OBSERVABLE_FROM_CLI_OUTPUT"),
        "source": {"format": fmt, "sha256": hashlib.sha256(data).hexdigest(), "events": len(events), "truncated": truncated, **info["extra"]},
        "warnings": sorted(set(warnings)),
    }
    return record


# ----------------------------------------------------------- record validation
def validate_record(record, where="record"):
    if not isinstance(record, dict) or record.get("schemaVersion") != RECORD_VERSION:
        raise InputError("%s: not an %s record" % (where, RECORD_VERSION))
    for key in ("recordId", "provider", "executionMode", "completeness", "usageScope"):
        if not isinstance(record.get(key), str):
            raise InputError("%s: '%s' must be a string" % (where, key))
    if record["executionMode"] not in EXECUTION_MODES or record["usageScope"] not in SCOPES:
        raise InputError("%s: invalid executionMode or usageScope" % where)
    for key in COUNT_FIELDS + COST_FIELDS + ("model", "runId", "agentRole"):
        field = record.get(key)
        if not isinstance(field, dict) or field.get("status") not in STATUSES:
            raise InputError("%s: '%s' must be an object with a valid status" % (where, key))
        status, value = field["status"], field.get("value")
        if status == "UNKNOWN" and value is not None:
            raise InputError("%s: '%s' is UNKNOWN but has a value" % (where, key))
        if status in ("MEASURED", "DERIVED") and value is None:
            raise InputError("%s: '%s' is %s but has no value" % (where, key, status))
        if key in COUNT_FIELDS and status in ("MEASURED", "DERIVED"):
            _nonneg_int(value, "%s.%s" % (where, key))
        if key in COST_FIELDS and status in ("MEASURED", "DERIVED") and key != "subscriptionUsage":
            try:
                if Decimal(value) < 0 or not Decimal(value).is_finite():
                    raise InvalidOperation
            except (InvalidOperation, TypeError, ValueError):
                raise InputError("%s.%s: value must be a non-negative decimal string" % (where, key))
            if not isinstance(field.get("currency"), str):
                raise InputError("%s.%s: currency is required" % (where, key))


# -------------------------------------------------------------------- summary
def summarize(records):
    seen = set()
    for index, record in enumerate(records):
        validate_record(record, "records[%d]" % index)
        if record["recordId"] in seen:
            raise InputError("duplicate recordId %s (same source supplied twice)" % record["recordId"][:16])
        seen.add(record["recordId"])
    groups = {}
    for record in records:
        groups.setdefault((record["provider"], record["executionMode"]), []).append(record)
    out = []
    for (provider, mode), items in sorted(groups.items()):
        entry = {"provider": provider, "executionMode": mode, "records": len(items),
                 "incompleteRecords": sum(1 for r in items if r["completeness"] != "COMPLETE"), "totals": {}, "costs": {}}
        for field in COUNT_FIELDS:
            vals = [r[field]["value"] if r[field]["status"] in ("MEASURED", "DERIVED") else 0 if r[field]["status"] == "NOT_APPLICABLE" else None for r in items]
            known_vals = [v for v in vals if v is not None]
            status = "UNKNOWN" if not known_vals else "COMPLETE" if len(known_vals) == len(vals) else "PARTIAL"
            entry["totals"][field] = {"status": status, "value": sum(known_vals) if known_vals else None,
                                      "knownRecords": len(known_vals), "totalRecords": len(vals)}
        for field in ("billedCost", "listPriceEstimate", "hostReportedEstimate"):
            buckets, unknown_count = {}, 0
            for r in items:
                f = r[field]
                if f["status"] not in ("MEASURED", "DERIVED"):
                    unknown_count += 1
                    continue
                key = (f["currency"], f.get("priceTableId"), f.get("priceTableVersion"), f.get("basis"))
                bucket = buckets.setdefault(key, {"currency": key[0], "priceTableId": key[1], "priceTableVersion": key[2], "basis": key[3],
                                                 "synthetic": f.get("priceTableSynthetic"), "value": Decimal(0), "records": 0})
                bucket["value"] += Decimal(f["value"])
                bucket["records"] += 1
            entry["costs"][field] = {
                "unknownRecords": unknown_count,
                "buckets": [dict(b, value=dec_str(b["value"])) for _, b in sorted(buckets.items(), key=lambda kv: tuple(str(x) for x in kv[0]))],
            }
        known_sub = sum(1 for r in items if r["subscriptionUsage"]["status"] in ("MEASURED", "DERIVED"))
        entry["costs"]["subscriptionUsage"] = {"unknownRecords": len(items) - known_sub, "knownRecords": known_sub,
                                               "note": "never converted to money or summed with other cost kinds"}
        out.append(entry)
    return {"schemaVersion": SUMMARY_VERSION, "records": len(records), "groups": out,
            "notes": ["Groups never mix provider, executionMode, currency, price table version, or cost kind.",
                      "PARTIAL totals are lower bounds over known records only."]}
