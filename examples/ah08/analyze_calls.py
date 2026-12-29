#!/usr/bin/env python3
"""Per-request breakdown of real Claude Code stream logs (stream-json), from raw data only. Calls no AI.

For every host call it separates what the host reports (the final result event) from what the stream shows per model request:
context size (fresh input + cache read + cache write), growth between requests, tool calls with the size of what they returned,
and the shares of the four token classes. Anything the stream does not contain stays UNKNOWN.

Usage: python analyze_calls.py LABEL=PATH_TO_stdout.log [LABEL=PATH ...] [--prompt-bytes LABEL=N ...] > report.json
"""
import json
import sys


def _text_len(content):
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(_text_len(c.get("text", c.get("content", ""))) if isinstance(c, dict) else _text_len(c) for c in content)
    return 0


def analyze(path, prompt_bytes=None):
    events = []
    with open(path, "rb") as handle:
        for line in handle.read().decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line:
                try:
                    obj = json.loads(line)
                except ValueError:
                    continue
                if isinstance(obj, dict):
                    events.append(obj)
    result = next((e for e in reversed(events) if e.get("type") == "result"), None)
    order, responses, tool_names = [], {}, {}
    for event in events:
        if event.get("type") == "assistant" and isinstance(event.get("message"), dict):
            msg = event["message"]
            mid = msg.get("id") or "anon-%d" % len(order)
            if mid not in responses:
                responses[mid] = {"usage": msg.get("usage") if isinstance(msg.get("usage"), dict) else None, "tools": []}
                order.append(mid)
            for block in msg.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    bid = block.get("id") or "anon-%d" % len(tool_names)
                    tool_names[bid] = (mid, str(block.get("name") or "?"), len(json.dumps(block.get("input", {}))))
                    responses[mid]["tools"].append({"id": bid, "name": str(block.get("name") or "?"), "inputChars": tool_names[bid][2], "resultChars": None})
    for event in events:
        if event.get("type") == "user" and isinstance(event.get("message"), dict):
            for block in event["message"].get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result" and block.get("tool_use_id") in tool_names:
                    mid = tool_names[block["tool_use_id"]][0]
                    for tool in responses[mid]["tools"]:
                        if tool["id"] == block["tool_use_id"]:
                            tool["resultChars"] = _text_len(block.get("content"))
    rows, previous = [], None
    for index, mid in enumerate(order, 1):
        u = responses[mid]["usage"] or {}
        fresh, read, write = u.get("input_tokens"), u.get("cache_read_input_tokens"), u.get("cache_creation_input_tokens")
        context = fresh + read + write if all(isinstance(v, int) for v in (fresh, read, write)) else None
        rows.append({"request": index, "context": context, "fresh": fresh, "cacheRead": read, "cacheWrite": write,
                     "growth": (context - previous) if (context is not None and previous is not None) else None,
                     "tools": [{k: t[k] for k in ("name", "inputChars", "resultChars")} for t in responses[mid]["tools"]]})
        previous = context if context is not None else previous
    contexts = [r["context"] for r in rows if r["context"] is not None]
    usage = (result or {}).get("usage") or {}
    model_usage = next(iter(((result or {}).get("modelUsage") or {}).values()), {}) if (result or {}).get("modelUsage") else {}
    total_in = sum(usage.get(k, 0) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")) if usage else None
    out = {
        "file": "<host log>", "available": bool(rows), "responsesInStream": len(rows), "hostNumTurns": (result or {}).get("num_turns"),
        "hostDurationMs": (result or {}).get("duration_ms"), "hostApiDurationMs": (result or {}).get("duration_api_ms"),
        "hostUsage": {"fresh": usage.get("input_tokens"), "cacheRead": usage.get("cache_read_input_tokens"), "cacheWrite": usage.get("cache_creation_input_tokens"),
                      "output": usage.get("output_tokens"), "thinking": model_usage.get("thinkingTokens")},
        "totalInput": total_in, "knownTokens": (total_in + usage.get("output_tokens", 0)) if usage else None,
        "contextSumFromStream": sum(contexts) if contexts and len(contexts) == len(rows) else None,
        "streamSumEqualsHostInput": (sum(contexts) == total_in) if contexts and len(contexts) == len(rows) and total_in is not None else None,
        "firstContext": contexts[0] if contexts else None, "lastContext": contexts[-1] if contexts else None,
        "requests": rows,
    }
    if usage and total_in:
        out["shares"] = {"cacheRead": round(usage.get("cache_read_input_tokens", 0) / (total_in + usage.get("output_tokens", 0)), 4),
                         "cacheWrite": round(usage.get("cache_creation_input_tokens", 0) / (total_in + usage.get("output_tokens", 0)), 4),
                         "output": round(usage.get("output_tokens", 0) / (total_in + usage.get("output_tokens", 0)), 4)}
    if prompt_bytes and contexts:
        out["promptBytes"] = prompt_bytes
        out["estimatedFixedOverheadOfFreshSession"] = {"value": contexts[0] - prompt_bytes // 4, "basis": "first request context minus prompt bytes divided by 4 (an estimate; the tokenizer is not available)"}
    return out


def main(argv):
    paths, prompts = {}, {}
    mode = "paths"
    for arg in argv:
        if arg == "--prompt-bytes":
            mode = "prompts"
            continue
        label, _, value = arg.partition("=")
        (paths if mode == "paths" else prompts)[label] = value
    report = {label: analyze(path, int(prompts[label]) if label in prompts else None) for label, path in paths.items()}
    sys.stdout.write(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
