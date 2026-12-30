#!/usr/bin/env python3
"""AH-18: workflow spec for condition B (baseline fields only) or C (B plus the AH-18 controls), same task, same limits. Calls no AI.

  make_spec.py --condition B|C --product cogic|peephole --project ROOT --sha SHA --task-id ID --run-id ID --prompt-file F
               --scope GLOB [GLOB ...] --context ENTRY [ENTRY ...] [--checks-profile P --checks-digest D --checks-output DIR] [--out FILE]

B uses only fields the baseline (tag harness-baseline-b-72f19e9) accepts, so one spec per condition runs on its own harness checkout.
The shared limits (total tokens, calls, retries, wall time, host timeout) are identical in B and C; only C adds the controls below.
Values are starting points taken from recorded runs (docs/AH_18_ADOPTION.md); they are not tuned on the comparison tasks.
"""
import argparse
import json
import sys

SHARED = {  # identical in B and C
    "cogic": {"maxAgentCalls": 3, "maxRetries": 1, "maxWallSeconds": 1200, "maxTokens": 250000, "onUnknownUsage": "block", "enforceStreamInput": True},
    "peephole": {"maxAgentCalls": 4, "maxRetries": 1, "maxWallSeconds": 1800, "maxTokens": 300000, "onUnknownUsage": "block", "enforceStreamInput": True},
}
# Only in C. Evidence: Cogic review 13,366 tokens (AH-15), first context 23.8k and 8-response stop at 295k (AH-14); Peephole review 28.2k, implementation 91-109k, first context 15.8k (AH-09, AH-10).
V2 = {
    "cogic": {"v2": True, "streamStopMode": "predicted", "reserveTokens": 30000, "perCallMaxTokens": 160000, "maxContextShare": 0.25},
    "peephole": {"v2": True, "streamStopMode": "predicted", "reserveTokens": 40000, "perCallMaxTokens": 160000, "maxContextShare": 0.25},
}


def build(a):
    budget = dict(SHARED[a.product])
    ctx = {"files": a.context, "maxBytes": 48000, "maxFileBytes": 16000, "retry": "excerpts"}
    if a.condition == "C":
        budget.update(V2[a.product])
        ctx["optimize"] = True
    with open(a.prompt_file, encoding="utf-8") as handle:
        prompt = handle.read()
    spec = {"schemaVersion": "ah.workflow.v1", "taskId": a.task_id, "runId": a.run_id, "projectId": a.product, "projectRoot": a.project,
            "commit": {"sha": a.sha, "check": "git"}, "host": "claude", "hosts": {"implementer": "claude", "reviewer": "claude"},
            "steps": {"plan": {"enabled": False}, "implement": {"prompt": prompt, "writeScope": a.scope}, "review": {"mode": "always"}},
            "context": ctx, "claudeStream": True, "budget": budget, "hostTimeoutSeconds": 420}
    if a.checks_profile:
        spec["checks"] = {"profile": a.checks_profile, "profileDigest": a.checks_digest, "outputRoot": a.checks_output}
    return spec


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--condition", choices=("B", "C"), required=True)
    p.add_argument("--product", choices=("cogic", "peephole"), required=True)
    for name in ("project", "sha", "task-id", "run-id", "prompt-file"):
        p.add_argument("--" + name, required=True)
    p.add_argument("--scope", nargs="+", required=True)
    p.add_argument("--context", nargs="+", default=[])
    p.add_argument("--checks-profile")
    p.add_argument("--checks-digest")
    p.add_argument("--checks-output")
    p.add_argument("--out")
    a = p.parse_args(argv)
    text = json.dumps(build(a), indent=2)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
