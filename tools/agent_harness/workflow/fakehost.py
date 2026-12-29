"""Scripted fake hosts for offline workflow runs and tests (no process, no network, no cost).

A script looks like:
  {"real": false, "roles": {"implementer": [<scenario>, ...], "reviewer": [...], "planner": [...]}}
Each role's list is indexed by that role's call number in the ledger, so a resumed process continues the
sequence; the last entry repeats. A scenario is:
  {"result": "text", "exitCode": 0, "stdout": "<raw override>", "stderr": "...", "delay": 0, "crash": false,
   "usage": {"input": 100, "output": 20, "cacheRead": 0, "cacheWrite": 0}, "cost": "0.001",
   "writes": {"relative/path": "text" | {"json": {...}}},
   "evidence": {"tests": {"passed": 10, "failed": 0, "skipped": 0}, "outcome": "PASS", "dir": "evidence", "bundle": "bundle.json"}}
"evidence" imitates the project's own test tooling writing a bundle for the current run; it is NOT a
property of any real host.
"""
import json
import os
import hashlib

from ..hosts.fake import FakeAdapter, Scenario


def _dump(obj):
    return (json.dumps(obj, indent=2, sort_keys=True) + "\n").encode("utf-8")


def write_evidence(project_root, spec, cfg):
    """Create test-results evidence plus a bundle for spec.run_id/spec.commit_sha (deterministic, with real SHA-256s)."""
    edir = cfg.get("dir", "evidence")
    base = os.path.join(project_root, edir)
    os.makedirs(base, exist_ok=True)
    tests = cfg.get("tests", {"passed": 10, "failed": 0, "skipped": 0})
    run_id = cfg.get("runId", spec.run_id)
    commit = cfg.get("commit", spec.commit_sha)
    content = _dump({"schemaVersion": "ah.test-results.v1", "runId": run_id, "commitSha": commit, **tests})
    with open(os.path.join(base, "tests.json"), "wb") as handle:
        handle.write(content)
    bundle = {
        "schemaVersion": "ah.evidence.v1", "runId": run_id, "taskId": spec.task_id, "projectId": spec.project_id, "commitSha": commit,
        "run": {"status": cfg.get("runStatus", "COMPLETED"), "exitCode": cfg.get("exitCode", 0), "startedAt": "2026-12-29T10:00:00Z", "finishedAt": "2026-12-29T10:01:00Z"},
        "evidence": [{"id": "tests", "kind": "test-results", "path": edir + "/tests.json", "sha256": hashlib.sha256(content).hexdigest()}],
        "claims": [{"type": "outcome", "status": cfg.get("outcome", "PASS")},
                   {"type": "tests", "evidenceId": "tests", "passed": cfg.get("claimPassed", tests["passed"]),
                    "failed": cfg.get("claimFailed", tests["failed"]), "skipped": cfg.get("claimSkipped", tests["skipped"])}],
    }
    with open(os.path.join(project_root, cfg.get("bundle", "bundle.json")), "wb") as handle:
        handle.write(_dump(bundle))


def _claude_stdout(sc):
    usage = sc.get("usage")
    event = {"type": "result", "subtype": "success", "is_error": bool(sc.get("isError", False)), "duration_ms": 10, "num_turns": 1,
             "session_id": "fake-session", "result": sc.get("result", "done"), "total_cost_usd": float(sc.get("cost", 0)) if "cost" in sc else None}
    if usage is not None:
        event["usage"] = {"input_tokens": usage.get("input", 0), "output_tokens": usage.get("output", 0),
                          "cache_read_input_tokens": usage.get("cacheRead", 0), "cache_creation_input_tokens": usage.get("cacheWrite", 0)}
        event["modelUsage"] = {"fake-model": {"inputTokens": usage.get("input", 0), "outputTokens": usage.get("output", 0),
                                              "cacheReadInputTokens": usage.get("cacheRead", 0), "cacheCreationInputTokens": usage.get("cacheWrite", 0)}}
    if event["total_cost_usd"] is None:
        del event["total_cost_usd"]
    return (json.dumps(event) + "\n").encode("utf-8")


def make_factory(script, project_root_for_writes=None, prompts=None):
    """`prompts`, when a list, receives (role, prompt) for every fake call so tests can check what a host was asked."""
    roles = (script or {}).get("roles", {})
    real = bool((script or {}).get("real", False))

    def factory(role, call_index, spec):
        seq = roles.get(role) or [{"result": "ok"}]
        sc = seq[min(call_index, len(seq) - 1)]
        writes = {}
        for rel, value in (sc.get("writes") or {}).items():
            writes[rel] = _dump(value["json"]) if isinstance(value, dict) else str(value).encode("utf-8")
        scenario = Scenario(stdout=sc["stdout"].encode("utf-8") if "stdout" in sc else _claude_stdout(sc), stderr=sc.get("stderr", "").encode("utf-8"),
                            exit_code=sc.get("exitCode", 0), delay_s=float(sc.get("delay", 0)), crash=bool(sc.get("crash", False)), writes=writes)
        adapter = FakeAdapter(scenario, flavor="claude", real=real)
        original = adapter.execute
        evidence_cfg = sc.get("evidence")

        def execute(argv, request, *args, **kwargs):
            if prompts is not None:
                prompts.append((role, request.prompt))
            if evidence_cfg is not None:
                write_evidence(spec.project_root, spec, evidence_cfg)
            return original(argv, request, *args, **kwargs)

        adapter.execute = execute
        return adapter

    return factory
