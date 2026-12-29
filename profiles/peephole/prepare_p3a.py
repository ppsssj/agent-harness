#!/usr/bin/env python3
"""Prepare the trusted files for the Peephole P3A pilot run. Nothing is executed and no AI is called.

Creates under --base (which must not exist; keep it OUTSIDE the clone): trusted/profile.json (a pilot-scoped copy of the
draft Peephole profile, status APPROVED for this pilot only), spec.json, evidence/, state/. The repository profile is not changed.

Usage: python profiles/peephole/prepare_p3a.py --clone DIR --base DIR [--commit SHA] [--on-unknown-usage allow|block]
"""
import argparse
import copy
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.environ.get("AH_TOOLS_DIR") or os.path.join(HERE, "..", "..", "tools"))

from agent_harness import jsonutil, profile as prof  # noqa: E402

CHECKS = ("format", "lint", "typecheck", "unit-tests")
WRITE_SCOPE = ["services/preview-worker/**", "tests/previewWorkerLog.test.ts"]

IMPLEMENT_PROMPT = """Task P3A-1: structured worker observability for the static Preview Worker (services/preview-worker). Read docs/P3_OBSERVABILITY_INVENTORY.md, services/preview-worker/worker.ts, ports.ts and tests/previewWorker.test.ts first.

Add structured, allowlisted log events for one job's run. Constraints and contract:
1. New file services/preview-worker/workerLog.ts. Export a WorkerLogEvent type and a small emitter. Every event is a plain JSON-serialisable object with schema "peephole.worker-log.v1", an `event` from a fixed union, and only allowlisted fields. Build each event field by field; never spread or copy an input object.
2. Event names (fixed union): job_started, cache_recheck, sandbox_allocated, phase_finished, job_completed, job_failed, cleanup_finished. Phase names (fixed union): fetch, install, build, publish. Outcomes (fixed union): ok, failed. cache_recheck result: reused or miss. job_failed carries only a PreviewJobErrorCode (use the existing type; an unknown value is logged as the literal "UNKNOWN").
3. Identification: use the existing jobId. Define correlationId as the jobId when it matches /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/, otherwise the literal "invalid-job-id". Document in a comment that jobId and correlationId must never become metric labels.
4. Durations: milliseconds measured with a monotonic clock (default performance.now(), injectable through an optional worker option for tests). Never compute a duration from Date. Round to a non-negative integer.
5. Queue wait: the queue lease has no enqueue time and you must NOT change the queue, the lease type or any SQL. Add an optional queueWaitMs to PreviewJobRunOptions; include queueWaitMs in job_started only when it is a finite number >= 0, otherwise omit it and set queueWaitKnown to false. Never invent a value.
6. Wire the events into PreviewJobWorker.run/runPipeline: job_started after startWorkerJob succeeds; cache_recheck around completeFromCache; sandbox_allocated with the allocation time; phase_finished per phase (also on failure, with outcome failed); job_completed or job_failed once; cleanup_finished with the time and ok/failed of workspace.destroy (a destroy failure must still be rethrown exactly as today).
7. Add an optional `log?: (event: WorkerLogEvent) => void` and an optional clock to PreviewJobWorkerOptions. Default: no output at all. A throwing sink, or a sink returning a rejected promise, must be swallowed and must not change any behaviour, ordering, error code or cleanup. Do not wire the sink into production composition or add any console output in this task.
8. Never log: tokens, environment values, user IP, secrets, user code, repository content, command lines or command output, error messages or stacks. Do not include the repository owner/name or the plan commands.
9. Do not change the execution contract, cache policy, concurrency defaults, error handling or retry behaviour, and do not touch any other file than the two you may write. Do not add Prometheus, Grafana, OpenTelemetry or a readiness endpoint, and no new dependency.
10. Add one NEW test file tests/previewWorkerLog.test.ts (Vitest, same style as tests/previewWorker.test.ts, fake ports) covering: event order for success; cache reuse; failure in each phase; destroy failure; deterministic durations with a fake clock; queueWaitKnown true/false; a throwing and a rejecting sink leave the outcome unchanged; allowlisted keys only; and that a secret placed in the plan, error message and repository fields never appears in the serialised events. Do not edit any existing test.
Code style (Prettier, no shell is available to you, so write it correctly): no semicolons, double quotes, trailing commas, 2-space indent, lines of at most 80 characters, same import style as worker.ts. Keep the change small and readable. Reply with a short list of the files you changed and any contract decision you made."""


def git(clone, *args):
    done = subprocess.run(["git", "-C", clone, *args], capture_output=True, text=True, check=True)
    return done.stdout.strip()


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def prepare(clone, base, commit=None, on_unknown="allow", max_calls=4, max_retries=1, wall=600, tokens=150000, cost="0.50", host_timeout=240):
    clone, base = os.path.abspath(clone), os.path.abspath(base)
    if os.path.commonpath([clone, base]) == clone:
        raise SystemExit("--base must be outside the clone")
    with open(os.path.join(HERE, "profile.json"), "rb") as handle:
        draft = json.loads(handle.read().decode("utf-8"))
    p = copy.deepcopy(draft)
    p["profileId"] = "peephole-p3a-pilot"
    p["status"] = "APPROVED"
    p["description"] = ("Pilot-scoped copy of the DRAFT Peephole profile for the P3A-1 run only; approved for this pilot by the requester in chat. "
                        "It requires only the four checks that can run on a Windows controller; the three real gVisor checks are NOT required here "
                        "because this change must not touch the sandbox and heavy host tests are out of scope. This weaker policy is not the repository profile.")
    p["evidence"] = {"requiredKinds": ["test-results"], "requiredChecks": list(CHECKS),
                     "policy": {"schemaVersion": "ah.policy.v1", "requiredClaims": ["outcome", "tests"], "requiredEvidenceKinds": ["test-results"],
                                "requiredChecks": list(CHECKS), "passRequiresEvidenceKinds": ["test-results"], "passRequiresMinPassedTests": 1,
                                "requireExpectedIdentity": True}}
    p["roles"]["implementer"]["write"] = list(WRITE_SCOPE)
    p["commands"]["verify"] = [c for c in p["commands"]["verify"] if c["id"] in CHECKS]
    # deterministic formatter run by the controller on the files the implementer changed (not evidence; `format` still decides)
    p["commands"]["fix"] = [{"id": "prettier-fix", "argv": ["npm", "exec", "--", "prettier", "--write", "--ignore-unknown", "{files}"], "timeoutSeconds": 120}]
    sha = commit or git(clone, "rev-parse", "HEAD")
    if git(clone, "rev-parse", "HEAD") != sha or git(clone, "status", "--porcelain"):
        raise SystemExit("the clone must be clean and at the pinned commit")
    os.makedirs(base)
    profile_path = os.path.join(base, "trusted", "profile.json")
    write(profile_path, json.dumps(p, indent=2) + "\n")
    with open(profile_path, "rb") as handle:
        digest = prof.profile_digest(prof.validate_profile(jsonutil.loads(handle.read())))
    evidence_out, state = os.path.join(base, "evidence"), os.path.join(base, "state")
    os.makedirs(evidence_out)
    os.makedirs(state)
    spec = {
        "schemaVersion": "ah.workflow.v1", "taskId": "p3a-1-worker-observability", "runId": "p3a-1-run-1", "projectId": "peephole", "projectRoot": clone,
        "commit": {"sha": sha, "check": "git"}, "host": "claude", "hosts": {"implementer": "claude", "reviewer": "codex"},
        "steps": {"plan": {"enabled": False}, "implement": {"prompt": IMPLEMENT_PROMPT, "writeScope": list(WRITE_SCOPE)}, "review": {"mode": "always"}},
        "checks": {"profile": profile_path, "profileDigest": digest, "outputRoot": evidence_out},
        "budget": {"maxAgentCalls": max_calls, "maxRetries": max_retries, "maxWallSeconds": wall, "maxTokens": tokens, "maxCost": cost,
                   "costCurrency": "USD", "costSource": "hostReportedEstimate", "onUnknownUsage": on_unknown},
        "hostTimeoutSeconds": host_timeout,
    }
    write(os.path.join(base, "spec.json"), json.dumps(spec, indent=2) + "\n")
    return {"base": base, "spec": os.path.join(base, "spec.json"), "profile": profile_path, "profileDigest": digest, "state": state, "evidence": evidence_out, "commit": sha}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clone", required=True)
    ap.add_argument("--base", required=True)
    ap.add_argument("--commit")
    ap.add_argument("--on-unknown-usage", choices=("block", "allow"), default="allow")
    args = ap.parse_args(argv)
    print(json.dumps(prepare(args.clone, args.base, args.commit, args.on_unknown_usage), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
