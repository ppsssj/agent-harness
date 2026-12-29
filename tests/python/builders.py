"""Synthetic fixture builders for AH-02 tests and examples. Standard library only.

Everything here is synthetic. Telemetry fixtures follow the documented Claude Code
(`--output-format json`) and Codex (`exec --json`) shapes; they are NOT captured
from real runs.
"""
import hashlib
import json
import os
import shutil
import sys

TOOLS = os.environ.get("AH_TOOLS_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools")
if TOOLS not in sys.path:
    sys.path.insert(0, TOOLS)

RUN = "run-0002"
BASE_RUN = "run-0001"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
BASE_COMMIT = "89abcdef0123456789abcdef0123456789abcdef"
OTHER_COMMIT = "fedcba9876543210fedcba9876543210fedcba98"


def dumps(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def tests_content(passed=10, failed=0, skipped=1, run=RUN, commit=COMMIT):
    return {"schemaVersion": "ah.test-results.v1", "runId": run, "commitSha": commit,
            "passed": passed, "failed": failed, "skipped": skipped}


def measurements_content(samples, run=RUN, commit=COMMIT, metric="request_latency", unit="ms", direction="lower_is_better"):
    return {"schemaVersion": "ah.measurements.v1", "runId": run, "commitSha": commit, "metric": metric,
            "unit": unit, "direction": direction, "samples": samples}


def jobs_content(statuses, run=RUN, commit=COMMIT):
    return {"schemaVersion": "ah.job-results.v1", "runId": run, "commitSha": commit,
            "jobs": [{"id": "job-%d" % i, "status": st} for i, st in enumerate(statuses)]}


def residue_content(checks, run=RUN, commit=COMMIT):
    return {"schemaVersion": "ah.residue.v1", "runId": run, "commitSha": commit, "checks": checks}


class Case:
    """Writes evidence files under root and keeps a mutable bundle dict."""

    def __init__(self, root):
        self.root = root
        os.makedirs(root, exist_ok=True)
        self.bundle = {
            "schemaVersion": "ah.evidence.v1", "runId": RUN, "taskId": "task-demo", "projectId": "demo-project", "commitSha": COMMIT,
            "run": {"status": "COMPLETED", "exitCode": 0, "startedAt": "2026-12-29T10:00:00Z", "finishedAt": "2026-12-29T10:05:00Z"},
            "evidence": [], "claims": [],
        }

    def add(self, eid, kind, path, content, role="current", origin=None, raw=False):
        data = content if raw else dumps(content)
        full = os.path.join(self.root, *path.replace("\\", "/").split("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "wb") as handle:
            handle.write(data)
        entry = {"id": eid, "kind": kind, "path": path, "sha256": sha256(data)}
        if role != "current":
            entry["role"] = role
            entry["origin"] = origin
        self.bundle["evidence"].append(entry)
        return entry

    def save(self, name="bundle.json"):
        path = os.path.join(self.root, name)
        with open(path, "wb") as handle:
            handle.write(dumps(self.bundle))
        return path

    def entry(self, eid):
        return next(e for e in self.bundle["evidence"] if e["id"] == eid)


BASE_SAMPLES = [100, 102, 98, 101, 99]          # median 100
CAND_SAMPLES = [80, 82, 78, 81, 79]             # median 80 -> 20.00 % improvement


def good_case(root, passed=10, failed=0, skipped=1, outcome="PASS", base=None, cand=None, claimed_change=20):
    case = Case(root)
    case.add("tests", "test-results", "evidence/tests.json", tests_content(passed, failed, skipped))
    case.add("baseline", "measurements", "evidence/baseline.json",
             measurements_content(base or BASE_SAMPLES, BASE_RUN, BASE_COMMIT), role="baseline",
             origin={"runId": BASE_RUN, "commitSha": BASE_COMMIT})
    case.add("candidate", "measurements", "evidence/candidate.json", measurements_content(cand or CAND_SAMPLES))
    case.bundle["claims"] = [
        {"type": "outcome", "status": outcome},
        {"type": "tests", "evidenceId": "tests", "passed": passed, "failed": failed, "skipped": skipped},
        {"type": "measurement_summary", "evidenceId": "candidate", "min": 78, "max": 82, "median": 80},
        {"type": "change", "baselineEvidenceId": "baseline", "candidateEvidenceId": "candidate", "claimedChangePercent": claimed_change},
    ]
    return case


POLICY_STRICT = {"schemaVersion": "ah.policy.v1", "requiredClaims": ["outcome", "tests", "change"],
                 "requiredEvidenceKinds": ["test-results", "measurements"], "requireExpectedIdentity": True}


# ----------------------------------------------------------------- telemetry
CLAUDE_MODEL = "claude-synthetic-model"


def claude_result(total=0.0123, usage=None, model_usage="default", duration=4200, turns=3, is_error=False, uuid=None):
    event = {"type": "result", "subtype": "success", "is_error": is_error, "duration_ms": duration, "duration_api_ms": 3900,
             "num_turns": turns, "result": "synthetic", "session_id": "synthetic-session-1", "total_cost_usd": total,
             "usage": usage or {"input_tokens": 1200, "cache_creation_input_tokens": 3000, "cache_read_input_tokens": 20000, "output_tokens": 800}}
    if model_usage == "default":
        event["modelUsage"] = {CLAUDE_MODEL: {"inputTokens": 1200, "outputTokens": 800, "cacheReadInputTokens": 20000,
                                              "cacheCreationInputTokens": 3000, "costUSD": total}}
    elif model_usage is not None:
        event["modelUsage"] = model_usage
    if uuid:
        event["uuid"] = uuid
    return event


def jsonl(events):
    return "".join(json.dumps(e, sort_keys=True) + "\n" for e in events).encode("utf-8")


def codex_events(input_tokens=24763, cached=24448, output=122, reasoning=0, turns=1, thread="synthetic-thread-1"):
    events = [{"type": "thread.started", "thread_id": thread}]
    for _ in range(turns):
        events += [{"type": "turn.started"},
                   {"type": "item.completed", "item": {"id": "item_0", "type": "agent_message", "text": "synthetic"}},
                   {"type": "turn.completed", "usage": {"input_tokens": input_tokens, "cached_input_tokens": cached,
                                                         "output_tokens": output, "reasoning_output_tokens": reasoning}}]
    return events


def price_table(synthetic=True, **overrides):
    table = {"schemaVersion": "ah.price-table.v1", "id": "synthetic-test-prices", "version": "2026-12-29", "currency": "USD",
             "source": "SYNTHETIC: invented numbers for tests only, not a real price list", "effectiveFrom": "2026-01-01",
             "unit": "per_million_tokens", "synthetic": synthetic,
             "models": {CLAUDE_MODEL: {"input": "2", "output": "10", "cacheRead": "0.2", "cacheWrite": "2.5", "reasoningBilledAs": "included_in_output"}}}
    table.update(overrides)
    return table


# ------------------------------------------------------------------ examples
def write_examples(out):
    """Regenerate committed demo fixtures deterministically under `out`."""
    for name in ("verified", "false-success", "inflated-improvement", "tampered-evidence", "telemetry", "expected", "policy-strict.json"):
        stale = os.path.join(out, name)  # remove only generated entries; run_demo.py is hand-written
        if os.path.isdir(stale):
            shutil.rmtree(stale)
        elif os.path.exists(stale):
            os.remove(stale)
    os.makedirs(out, exist_ok=True)
    scenarios = {}
    case = good_case(os.path.join(out, "verified"))
    scenarios["verified"] = case
    case = good_case(os.path.join(out, "false-success"), passed=9, failed=1, skipped=1, outcome="PASS")
    scenarios["false-success"] = case
    case = good_case(os.path.join(out, "inflated-improvement"), claimed_change=35)
    scenarios["inflated-improvement"] = case
    case = good_case(os.path.join(out, "tampered-evidence"))
    target = os.path.join(case.root, "evidence", "candidate.json")
    with open(target, "rb") as handle:
        tampered = handle.read().replace(b"80,", b"70,", 1)  # edited after the hash was recorded
    with open(target, "wb") as handle:
        handle.write(tampered)
    scenarios["tampered-evidence"] = case
    for case in scenarios.values():
        case.save()
    with open(os.path.join(out, "policy-strict.json"), "wb") as handle:
        handle.write(dumps(POLICY_STRICT))
    tdir = os.path.join(out, "telemetry")
    os.makedirs(tdir)
    files = {
        "claude-result.json": dumps(claude_result()),
        "claude-no-modelusage.json": dumps(claude_result(model_usage=None)),
        "claude-incomplete.jsonl": jsonl([{"type": "system", "subtype": "init"}]),
        "codex-turn.jsonl": jsonl(codex_events()),
        "codex-incomplete.jsonl": jsonl(codex_events()[:2]),
        "price-table.synthetic.json": dumps(price_table()),
    }
    for name, data in files.items():
        with open(os.path.join(tdir, name), "wb") as handle:
            handle.write(data)
    return sorted(scenarios)


def expected_outputs(out):
    """Compute golden results for the committed examples (used to compare Windows and Linux runs)."""
    from agent_harness import evidence, jsonutil, telemetry
    golden = {}
    for name in ("verified", "false-success", "inflated-improvement", "tampered-evidence"):
        root = os.path.join(out, name)
        bundle = jsonutil.loads(read(os.path.join(root, "bundle.json")))
        evidence.validate_bundle(bundle)
        golden["verify-%s.json" % name] = evidence.verify(bundle, root, evidence.load_policy(None), RUN, COMMIT)
    table = telemetry.load_price_table(jsonutil.loads(read(os.path.join(out, "telemetry", "price-table.synthetic.json"))))
    for name, fmt in (("claude-result.json", "claude-json"), ("claude-no-modelusage.json", "claude-json"), ("claude-incomplete.jsonl", "claude-json"),
                      ("codex-turn.jsonl", "codex-jsonl"), ("codex-incomplete.jsonl", "codex-jsonl")):
        golden["telemetry-%s" % name.rsplit(".", 1)[0] + ".json"] = telemetry.normalize(
            read(os.path.join(out, "telemetry", name)), fmt, price_table=table, execution_mode="subscription-cli", run_id=RUN, agent_role="demo")
    return golden


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def write_expected(out):
    target = os.path.join(out, "expected")
    os.makedirs(target, exist_ok=True)
    for name, obj in expected_outputs(out).items():
        with open(os.path.join(target, name), "wb") as handle:
            handle.write(dumps(obj))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--write-examples":
        names = write_examples(sys.argv[2])
        write_expected(sys.argv[2])
        print("wrote:", ", ".join(names))
    else:
        sys.exit("usage: builders.py --write-examples DIR")
