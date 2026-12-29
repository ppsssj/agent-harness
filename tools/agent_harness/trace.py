"""Post-hoc summary of a Claude Code stream (`--output-format stream-json --verbose`): turns, tool calls, tool-result sizes, context growth.

It reads the raw host log only; it never decides anything and never changes the telemetry totals (those come from the final result
event through `telemetry.normalize`). Every figure the stream does not contain is UNKNOWN, never 0. A message that the host splits
into several events (one per content block) is counted once, by its message id.
"""
import json

MAX_BYTES = 64 * 1024 * 1024


def _unknown(reason):
    return {"status": "UNKNOWN", "value": None, "reason": reason}


def _known(value):
    return {"status": "MEASURED", "value": value}


def _text_len(content):
    if isinstance(content, str):
        return len(content)
    if isinstance(content, list):
        return sum(_text_len(c.get("text", c.get("content", ""))) if isinstance(c, dict) else _text_len(c) for c in content)
    return 0


def summarize_claude_stream(data):
    """data: raw stdout bytes. Returns {"available": bool, ...}; `available` is False for the single-result json mode."""
    if not isinstance(data, (bytes, bytearray)) or len(data) > MAX_BYTES:
        return {"available": False, "reason": "NO_OR_TOO_LARGE_INPUT"}
    events = []
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict):
            events.append(obj)
    assistants = [e for e in events if e.get("type") == "assistant" and isinstance(e.get("message"), dict)]
    if not assistants:
        return {"available": False, "reason": "NO_ASSISTANT_EVENTS_IN_OUTPUT"}
    seen, messages, tools, tool_ids = set(), [], {}, {}
    for event in assistants:
        message = event["message"]
        mid = message.get("id")
        usage = message.get("usage") if isinstance(message.get("usage"), dict) else None
        for block in message.get("content") or []:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                bid = block.get("id") or ("anon-%d" % len(tool_ids))
                if bid not in tool_ids:
                    name = str(block.get("name") or "UNKNOWN_TOOL")[:40]
                    tool_ids[bid] = name
                    tools[name] = tools.get(name, 0) + 1
        if mid is not None and mid in seen:
            continue  # one model response, however many events carried its content blocks
        if mid is not None:
            seen.add(mid)
        if usage is not None:
            read = usage.get("cache_read_input_tokens")
            write = usage.get("cache_creation_input_tokens")
            fresh = usage.get("input_tokens")
            parts = [v for v in (read, write, fresh) if isinstance(v, int) and not isinstance(v, bool)]
            context = sum(parts) if len(parts) == 3 else None
            out = usage.get("output_tokens")
            messages.append({"context": context, "output": out if isinstance(out, int) and not isinstance(out, bool) else None})
    results = []
    for event in events:
        if event.get("type") == "user" and isinstance(event.get("message"), dict):
            for block in event["message"].get("content") or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    results.append((tool_ids.get(block.get("tool_use_id"), "UNKNOWN_TOOL"), _text_len(block.get("content"))))
    contexts = [m["context"] for m in messages if m["context"] is not None]
    by_tool = {}
    for name, size in results:
        entry = by_tool.setdefault(name, {"results": 0, "chars": 0, "maxChars": 0})
        entry["results"] += 1
        entry["chars"] += size
        entry["maxChars"] = max(entry["maxChars"], size)
    return {
        "available": True,
        "modelResponses": _known(len(messages)) if len(seen) == len(messages) or not seen else _unknown("MESSAGE_IDS_PARTIAL"),
        "toolCalls": _known(sum(tools.values())),
        "toolCallsByName": dict(sorted(tools.items())),
        "toolResultChars": _known(sum(s for _, s in results)) if results or not tools else _unknown("TOOL_RESULTS_NOT_IN_STREAM"),
        "toolResultsByName": dict(sorted(by_tool.items())),
        "firstContextTokens": _known(contexts[0]) if contexts else _unknown("PER_MESSAGE_USAGE_ABSENT"),
        "lastContextTokens": _known(contexts[-1]) if contexts else _unknown("PER_MESSAGE_USAGE_ABSENT"),
        "sumOfContextTokens": _known(sum(contexts)) if contexts and len(contexts) == len(messages) else _unknown("PER_MESSAGE_USAGE_ABSENT_OR_PARTIAL"),
        "perResponseOutputTokens": [m["output"] for m in messages],
    }
