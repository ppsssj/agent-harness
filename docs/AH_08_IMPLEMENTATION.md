# AH-08 Implementation

Python 3.11+ standard library only; no new dependency, framework, database or dashboard. Everything reuses the AH-04 to AH-07 pieces (controller, runner, fixers, context packs, stream trace, usage report). Design and reasons: [AH_08_OPTIMIZATION_DESIGN.md](AH_08_OPTIMIZATION_DESIGN.md). Checks: [AH_08_VERIFICATION.md](AH_08_VERIFICATION.md).

## 1. What changed

| Piece | File | Change |
| --- | --- | --- |
| Failure class and locations | `runner.py` | `classify_failure`, `failure_locations` (ESLint stylish, tsc, `path:line:col`, Prettier warnings); `summarize_failure` now returns `class` and `locations` and analyses the lines with their indentation kept (ESLint lines are recognised by it) |
| Fast failure | `runner.py` | `run_checks(..., fail_fast=)`; profile key `commands.failFast` (boolean, off by default); a skipped check is `NOT_RUN` with `SKIPPED_AFTER_EARLIER_FAILURE` |
| Context selection | `contextpack.py` | `path#L10-L80` ranges; `volatile` globs order the files the step may write last; `excerpt_pack` builds the retry excerpts and says whether they are complete; `review_pack` reports `missing` and `diffTruncated` and takes a `base` commit |
| Retry context | `workflow/controller.py` | on a retry the pack is replaced by excerpts when every failed check printed locations inside changed files, otherwise the whole pack is used; the choice and the fallback reason are in the `context_pack` event (`mode`, `fallback`) |
| Review gate | `workflow/controller.py` | a `review_context` event records what the reviewer was given; an incomplete input stops the run with `REVIEW_CONTEXT_INCOMPLETE` before any reviewer call |
| Retry report | `workflow/budget.py`, controller | `retry_preview` is written into every `retry` event; it is a report, never a limit |
| Stream input cap | `hosts/stream_usage.py`, `hosts/process.py`, `hosts/base.py`, `hosts/claude.py`, `hosts/contract.py`, `roles.py`, `workflow/budget.py`, `workflow/spec.py`, controller | `budget.enforceStreamInput` (needs `claudeStream`): the child is stopped once the completed responses' input-side tokens reach the remaining total budget; failure reason `STREAM_INPUT_TOKEN_CAP`, never retried |
| Modes | `workflow/routing.py`, `spec.py` | `routing.mode` floors validated at load time; `suggest_mode` |
| Deterministic only | `workflow/cli_workflow.py` | `ah workflow checks --project --profile --profile-digest --commit --run-id --out`: no model call; APPROVED profile, owner digest, evidence outside the project, tree hashed before and after |
| Cost view | `workflow/usage_report.py`, CLI | `workflow usage --price-weights FILE` adds an estimated cost per token class; `examples/ah08/implied-price-weights.json` holds the weights implied by the host's estimates, with their basis |
| Analysis | `examples/ah08/analyze_calls.py` | per-request breakdown of stream logs |
| Review target for a committed change | `examples/ah07/experiment/evaluate_clone.py` | `--base` judges a committed result against its start commit |

## 2. Spec and profile keys added

| Key | Meaning | Default |
| --- | --- | --- |
| `context.retry` | `excerpts` or `full` | `excerpts` |
| `context.excerptLines` | lines of context around an error (5 to 100) | 20 |
| `context.stableFirst` | order writable files last | true |
| `context.files[]` | may be `path#Lfrom-Lto` | whole files |
| `budget.enforceStreamInput` | stream-monitored input-side cap | false |
| `routing.mode` | `lightweight`, `standard`, `high_assurance` | none |
| profile `commands.failFast` | skip checks after the first failure | false |

The profile digest covers `commands`, so `failFast` is part of what the owner approves.

## 3. Behaviour that stays exactly as it was

Approvals, the total token budget with cache reads, UNKNOWN blocking, call and retry limits, write-scope detection, the policy and profile digests, the tree snapshot checks, the review `risk` triggers and the rule that a run completes only from a fresh VERIFIED result with every required check passed.

## 4. Limits

- Retry excerpts depend on what a check prints. A tool whose output has no `file:line` form gets the whole-pack fallback, which costs what it cost before.
- The classifier is a label from output patterns; it has no say in pass or fail.
- `failFast` saves time, not tokens, and is off unless the owner puts it in the approved profile.
- The stream cap needs the stream output, covers the input side only and acts after the response that crosses it; the real CLI's delivery timing is unverified.
- `routing.mode` constrains the spec; it cannot know whether a given change is sensitive. `suggest_mode` needs the sensitive globs from the project.
- The checks command runs no fixers and does not decide what to run; it applies the profile as approved.
- The real-model effect of every item here is unmeasured.
