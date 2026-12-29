"""Deterministic usage report for one run, computed from its ledger only (no model, no estimate): per call and per step.

Every number is copied or summed from recorded host-call telemetry; a value the host did not report is UNKNOWN and is never
added as zero. Totals therefore carry the count of calls whose usage was unknown.
"""
from decimal import Decimal


def _val(telemetry, key):
    field = (telemetry or {}).get(key) or {}
    return field.get("value") if field.get("status") in ("MEASURED", "DERIVED") else None


def usage_report(events):
    calls, steps, totals = [], {}, {"calls": 0, "unknownUsageCalls": 0, "inputTokens": 0, "cachedInputTokens": 0, "cacheWriteTokens": 0, "outputTokens": 0,
                                    "totalInputTokens": 0, "knownTokens": 0, "hostReportedCost": Decimal(0), "unknownCostCalls": 0, "durationMs": 0}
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
               "turns": ((tel.get("source") or {}).get("turnCount") or {}).get("value"), "changedPaths": d.get("changedPaths"), "trace": d.get("trace")}
        known = row["totalInputTokens"] is not None and row["outputTokens"] is not None
        row["knownTokens"] = row["totalInputTokens"] + row["outputTokens"] if known else None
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
        if row["hostReportedCost"] is not None:
            totals["hostReportedCost"] += Decimal(row["hostReportedCost"])
        else:
            totals["unknownCostCalls"] += 1
    totals["hostReportedCost"] = str(totals["hostReportedCost"])
    return {"calls": calls, "byStep": steps, "totals": totals,
            "note": "known tokens = total input (fresh + cache read + cache write) + output as the host reported them; cost is a host client estimate, not billing"}
