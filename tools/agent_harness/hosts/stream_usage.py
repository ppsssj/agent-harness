"""Input-side token usage read from a Claude Code stream while the call is still running.

Each completed model response in `--output-format stream-json` carries the usage of its own request. In the real logs of this project
the sum over distinct response ids of (fresh input + cache read + cache write) equals the host's final total input exactly, so this
number is reliable for the input side. Output tokens are NOT usable mid-stream (the per-response figure in the stream is a snapshot,
not the final count), so a cap built on this module limits input-side tokens only, and only up to the last *completed* response:
the request that is in flight when the cap is crossed is already paid for. Standard library only.
"""
import json


def input_side_tokens(data):
    """Return (cumulative input-side tokens, number of distinct responses with usage) from raw stream bytes; a partial last line is ignored."""
    seen, total = set(), 0
    lines = data.decode("utf-8", "replace").split("\n")
    if not data.endswith(b"\n"):
        lines = lines[:-1]  # the last line may still be arriving
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict) or event.get("type") != "assistant" or not isinstance(event.get("message"), dict):
            continue
        message = event["message"]
        usage = message.get("usage")
        mid = message.get("id")
        if not isinstance(usage, dict) or mid is None or mid in seen:
            continue
        parts = [usage.get(k) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
        if all(isinstance(p, int) and not isinstance(p, bool) and p >= 0 for p in parts):
            seen.add(mid)
            total += sum(parts)
    return total, len(seen)


def response_sizes(data):
    """Input-side tokens of each distinct completed response, in stream order."""
    seen, sizes = set(), []
    lines = data.decode("utf-8", "replace").split("\n")
    if not data.endswith(b"\n"):
        lines = lines[:-1]
    for line in lines:
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) and event.get("type") == "assistant" else None
        usage = message.get("usage") if isinstance(message, dict) else None
        mid = message.get("id") if isinstance(message, dict) else None
        if not isinstance(usage, dict) or mid is None or mid in seen:
            continue
        parts = [usage.get(k) for k in ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
        if all(isinstance(p, int) and not isinstance(p, bool) and p >= 0 for p in parts):
            seen.add(mid)
            sizes.append(sum(parts))
    return sizes


def make_predictive_cap_monitor(cap):
    """Stops when the next response cannot fit: completed total + the last response's context > cap.

    Contexts only grow within a call, so the next response costs at least as much as the last. This stops one response earlier than the
    completed-total monitor and avoids most of the overshoot, at the price of sometimes stopping a call that was about to finish
    (its edits stay on disk). It never stops before the first response completes.
    """
    def monitor(data):
        sizes = response_sizes(data)
        if not sizes:
            return None
        total = sum(sizes)
        return "STREAM_PREDICTED_TOKEN_CAP:%d" % total if total + sizes[-1] > cap else None
    return monitor


def make_input_cap_monitor(cap):
    """A monitor for process.run_process: returns a stop reason once the completed responses' input-side tokens reach `cap`."""
    def monitor(data):
        total, _ = input_side_tokens(data)
        return "STREAM_INPUT_TOKEN_CAP:%d" % total if total >= cap else None
    return monitor
