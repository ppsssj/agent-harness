# Session context: PR-level record fields and how to compare long and task-sized sessions

Scope: observation of real development only. No model-call experiment is run for this. Instrument: `examples/dev-env/measure/session_context_stats.py` (local logs, numbers only). Context = input + cache read + cache write per response.

## Current state (retrospective, 2026-12-31; two marathon sessions, so these are two data points, not a distribution)
| Project | Session | Responses | Peak / median context | Input-side tokens | Share above 400k / 200k | Compactions |
| --- | --- | --- | --- | --- | --- | --- |
| Cogic | one session since 2026-12-24 | 1,960 | 967k / 460k | 910 M | 78 % / 95 % | 5 |
| Peephole | session since 2026-12-28 | 805 | 966k / 447k | 383 M | 76 % / 95 % | 3 |
| Peephole | later short session | 246 | 500k / 292k | 71 M | 36 % / 88 % | 0 |
Compactions happened, yet the contexts stayed in the hundreds of thousands: compaction alone did not keep the context small. The first 20 responses of the later Peephole session read 94k characters of tool results (6 Read calls); the Cogic marathon began with 20k. Cross-session repeat reads cannot be computed yet (each project has one long session in the logs).

## Fields added to the PR record (see `DEV_ENV_IMPROVEMENT.md` section 7)
```
- Session policy: L (continue in the long session) | T (task-sized: new session for this PR, short handoff note)
- Sessions touching this PR: count; ids (first 8 characters)
- Context (from session_context_stats.py, summed or maxed over the sessions of this PR): responses __; peak context __ k; median __ k; share of input-side tokens above 400k __ %; compactions __
- Input-side tokens by class (ccusage / script): fresh __ / cache read __ / cache write __; output __
- Recovery after a reset (T only): handoff note __ characters; input-side tokens and tool-result characters in the first 20 responses of each new session __ ; Reads of files an earlier session of this project already read __ ; minutes until the first useful edit __ (UNKNOWN allowed)
- Quality: CI failures __; real defects found in review/tests __ ; defects after merge __ (later); user corrections __; rework commits after "ready" __
- Size (for stratifying): changed files __ ; changed lines __
```

## How to compare policies L and T (no new experiment)
- **Assignment.** Alternate by PR in the order PRs are opened, per product, excluding urgent fixes; write the policy in the PR before starting. Both products keep their normal roadmap; this only decides when a new session starts (a PR is one task; T starts a fresh session at the PR start and does not carry the old transcript, only a note of at most 1,500 characters: goal, files, decisions, open points).
- **What counts as cost.** Everything spent on the PR, in every session: input-side tokens by class, output tokens, and the recovery items above (first-20-response tokens and re-reads after each reset), plus minutes. A single estimated figure uses stated multipliers (fresh input 1, cache read 0.1, cache write 2 for the 1-hour cache, output 5) and is labelled an estimate; it is never billing and the real subscription quota is not observable. Report class totals first.
- **What counts as quality.** CI failures, real defects found by tests/review, post-merge defects, user corrections, rework commits. A policy is not better if quality is worse, whatever the tokens.
- **Decision rule.** Needs at least 8 PRs per policy per product before a claim (fewer: report as a log). Compare medians and ranges within size strata (changed lines tertiles) or between pairs of similar PRs; no means of small samples. T is kept only if (1) median estimated cost including recovery is lower by more than the spread seen between PRs of the same policy, and (2) quality is not worse on any of: CI failures, real defects, user corrections.
- **Stop rules.** Stop T for a product after two consecutive PRs with rework caused by lost context (the PR record says why); stop the study after 6 weeks if fewer than 8 PRs per policy were completed (report what exists); stop and keep L if recovery cost exceeds the saving in 4 of the first 6 T PRs.
- **Threats to state in the result:** PR size and kind differ; the long sessions also carried non-PR work; compaction timing; one person's habits; the Codex review trial changes defect counts for the PRs in it (mark them); the model and tools may change during the study (record versions from the `init` event).
- **Confounders cannot be removed** without the A/B model-call experiments that are out of scope here; the study can falsify a large effect, not prove a small one.
