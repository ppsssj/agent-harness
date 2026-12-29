"""Deterministic usage report for one run, computed from its ledger only (no model, no estimate): per call and per step.

Every number is copied or summed from recorded host-call telemetry; a value the host did not report is UNKNOWN and is never
added as zero. Totals therefore carry the count of calls whose usage was unknown.
"""
from decimal import Decimal


def _val(telemetry, key):
    field = (telemetry or {}).get(key) or {}
    return field.get("value") if field.get("status") in ("MEASURED", "DERIVED") else None


def class_costs(row, weights):
    """USD per token class for one call under `weights` (USD per million tokens), or None if a class is unknown. An estimate, never a billed figure."""
    parts = {"fresh": row.get("inputTokens"), "cacheRead": row.get("cachedInputTokens"), "cacheWrite": row.get("cacheWriteTokens"), "output": row.get("outputTokens")}
    if any(v is None for v in parts.values()):
        return None
    return {k: round(v * float(weights["perMillion"][k]) / 1e6, 6) for k, v in parts.items()}


def usage_report(events, weights=None):
    calls, steps, totals = [], {}, {"calls": 0, "unknownUsageCalls": 0, "inputTokens": 0, "cachedInputTokens": 0, "cacheWriteTokens": 0, "outputTokens": 0,
                                    "totalInputTokens": 0, "knownTokens": 0, "hostReportedCost": Decimal(0), "unknownCostCalls": 0, "durationMs": 0, "usageSourceDisagreementCalls": 0, "partialObservedInputSideTokens": 0}
    for event in events:
        if event["type"] != "host_call":
            continue
        d, tel = event["data"], event["data"].get("telemetry") or {}
        if d.get("executionStatus") == "BLOCKED" and not tel:
            calls.append({"seq": event["seq"], "step": d.get("step"), "role": d.get("role"), "host": d.get("host"), "executionStatus": "BLOCKED",
                          "failureReasons": d.get("failureReasons"), "spawned": False})
            continue
        row = {"seq": event["seq"], "step": d.get("step"), "role": d.get("role"), "host": d.get("host"), "model": _val(tel, "model"),
               "executionStatus": d.get("executionStatus"), "spawned": True, "durationMs": d.get("durationMs"), "promptBytes": d.get("promptBytes"),
               "inputTokens": _val(tel, "inputTokens"), "cachedInputTokens": _val(tel, "cachedInputTokens"), "cacheWriteTokens": _val(tel, "cacheWriteTokens"),
               "outputTokens": _val(tel, "outputTokens"), "totalInputTokens": _val(tel, "totalInputTokens"),
               "reasoningTokens": _val(tel, "reasoningTokens"), "hostReportedCost": (tel.get("hostReportedEstimate") or {}).get("value"),
               "turns": ((tel.get("source") or {}).get("turnCount") or {}).get("value"), "usageSources": (tel.get("source") or {}).get("usageSources"), "partialUsage": d.get("partialUsage"), "sessionId": (d.get("sessionId") or {}).get("value") if isinstance(d.get("sessionId"), dict) else None, "changedPaths": d.get("changedPaths"), "trace": d.get("trace")}
        src = row["usageSources"]
        row["usageSourcesAgree"] = src["agree"] if isinstance(src, dict) else None  # None: only one source existed, nothing to compare
        row["perRunKnownTokens"] = src["runUsageInputTokens"] + src.get("runUsageOutputTokens", 0) if isinstance(src, dict) and "runUsageOutputTokens" in src else None
        known = row["totalInputTokens"] is not None and row["outputTokens"] is not None
        row["knownTokens"] = row["totalInputTokens"] + row["outputTokens"] if known else None
        if weights is not None:
            row["costByClassEstimate"] = class_costs(row, weights)
        calls.append(row)
        step = steps.setdefault(d.get("step"), {"calls": 0, "knownTokens": 0, "unknownUsageCalls": 0, "durationMs": 0})
        step["calls"] += 1
        step["durationMs"] += d.get("durationMs") or 0
        totals["calls"] += 1
        totals["durationMs"] += d.get("durationMs") or 0
        if known:
            for key in ("inputTokens", "cachedInputTokens", "cacheWriteTokens", "outputTokens", "totalInputTokens"):
                totals[key] += row[key] or 0
            totals["knownTokens"] += row["knownTokens"]
            step["knownTokens"] += row["knownTokens"]
        else:
            totals["unknownUsageCalls"] += 1
            step["unknownUsageCalls"] += 1
        if row["usageSourcesAgree"] is False:
            totals["usageSourceDisagreementCalls"] += 1
        if not known and isinstance(row["partialUsage"], dict):
            totals["partialObservedInputSideTokens"] += row["partialUsage"].get("observedInputSideTokens") or 0  # a lower bound, never added to knownTokens
        if row["hostReportedCost"] is not None:
            totals["hostReportedCost"] += Decimal(row["hostReportedCost"])
        else:
            totals["unknownCostCalls"] += 1
    totals["hostReportedCost"] = str(totals["hostReportedCost"])
    if weights is not None:
        known = [c["costByClassEstimate"] for c in calls if c.get("costByClassEstimate")]
        totals["costByClassEstimate"] = {k: round(sum(c[k] for c in known), 6) for k in ("fresh", "cacheRead", "cacheWrite", "output")} if known else None
        totals["costByClassBasis"] = weights.get("basis")
    return {"calls": calls, "byStep": steps, "totals": totals,
            "note": "known tokens = total input (fresh + cache read + cache write) + output as the host reported them; cost is a host client estimate, not billing"}
