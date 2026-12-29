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


def make_input_cap_monitor(cap):
    """A monitor for process.run_process: returns a stop reason once the completed responses' input-side tokens reach `cap`."""
    def monitor(data):
        total, _ = input_side_tokens(data)
        return "STREAM_INPUT_TOKEN_CAP:%d" % total if total >= cap else None
    return monitor
