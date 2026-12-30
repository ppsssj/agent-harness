# AH-18: Peephole P3B-1 pilot, ready for approval (exploratory, no isolation infrastructure)

Status: **prepared, not run.** No model call has been made for the pilot. Supersedes section 2 (isolation) of `AH_18_PILOT_APPROVAL.md` on the owner's instruction: no separate Windows account, no VM, no isolation tooling. Step 0 result: `AH_18_GUARD_CHECK_RESULT.md` (the guard was not exercised).

## Stated limitation (to be repeated in the results document)

Read isolation is **not** technically guaranteed. Every condition can read any file this Windows user can read; the harness restricts tool names, not paths, and A/A+ have a shell. Controls used instead: (1) a separate history-clean clone and a new session per run; (2) the same access rules in the prompt of every condition; (3) `--no-session-persistence` in every condition, so the runs write no transcripts; (4) an audit of the tool-call log after each run (`examples/ah18/p3b1/audit_access.py`): a call that mentions forbidden material (evidence folder, acceptance test, evaluator, `harness-runs`, `.claude/projects`, other runs' directories) makes the run **INVALID**, an absolute path outside the worktree is flagged for a person. The audit reads only logged tool-call inputs; a shell command can build a path at run time and host-internal reads are not logged. **"No violation observed" is not evidence of isolation and is never reported as such.** The runs are an exploratory pilot.

## What was prepared (no AI)

| Item | State |
| --- | --- |
| Prompt | frozen `TASK_PROMPT.md` (SHA-256 `c8310080...`, matches `SHA256SUMS`) byte for byte + `access_rules.txt`; composed SHA-256 `a6b20647...`; identical in A, A+, B, C. Reference, hidden test, evaluator and spec section 3/6 were not opened |
| Clone | `prepare_clone.py`: no remote, no branch, nothing newer than `94dc11b` (tested; real Peephole clone + `npm ci` took 15 s) |
| Baseline | the four checks pass on the clean clone through the A+ gate in 49 s |
| A / A+ | `run_plain.py`: `claude -p` stream-json, shell allowed, flags mirror the harness adapter, input-side cap 300,000 enforced by the same stream monitor (completed mode); API credentials refused; A+ adds the Stop hook `gate.py` (4 checks + scope check, at most 2 continuations). The gate script is tested on the real clone (clean: exit 0; stray file: exit 2, then allowed after the limit). Whether Claude Code continues the session after a Stop-hook exit 2 in `-p` mode is **unverified until the first A+ run**; if it does not, A+ is reported as not available |
| B / C | specs from `make_spec.py` (B baseline fields only; C adds `v2`, predicted stop, reserve 40,000, per-call 160,000, `maxContextShare`, `context.optimize`); trusted profile `make_profile.py` (format, lint, typecheck, unit-tests); minimal pack of `TASK_SPEC` section 5 (4 entries, 11,632 bytes, about 2,945 tokens estimated); both specs pass `workflow plan` on their own harness (B on a checkout of the baseline tag, C on the PR head) |
| Tests | 463 tests OK locally, including 10 new for the tooling |
| Model | `claude-sonnet-5-5`: A/A+ pass `--model`; the workflow does not wire a model flag, so B/C use the host default, which was `claude-sonnet-5-5` in the guard check and the AH-15 logs. **Every run's stream is checked for the model id; a different id invalidates the run.** Effort: no flag is passed anywhere (host default for all) |

## Differences between conditions (recorded)

| | A | A+ | B | C |
| --- | --- | --- | --- | --- |
| Implementer shell | yes | yes | no | no |
| Verification | agent's own | agent's own + Stop gate (max 2) | controller runs 4 checks | same |
| Review | none | none | independent review call | same |
| Context | self-explored | self-explored | controller pack (4 entries) | same, `optimize` |
| Retries | none | gate continuations | 1 | 1 |
| Token control | external completed-mode cap 300,000 | same | harness completed-mode cap | predicted stop, per-call 160,000, review reserve 40,000 |
| Harness-generated text | none | gate failure text | pack, review, retry text | same as B |

The shell difference is a property of the systems compared, not of one optimization: results are reported as **system-level** (A vs B vs C, A+ vs C) and **optimization-level** (B vs C only). B vs C differ in the AH-18 fields only (checked by a test); C with the new fields off is not assumed to equal B.

## Approval requested (not yet granted)

| | |
| --- | --- |
| Runs | 4 (A, A+, B, C), one each; order B, C, A, A+, 10 minutes apart; fresh clone and session per run |
| Calls | A 1 session; A+ 1 session (+ up to 2 gate continuations); B up to 4 calls; C up to 4 calls: **at most 10 harness calls plus 2 continuations** |
| Tokens | hard cap per run 300,000 input-side (a stopped call can exceed it by one response; output tokens not capped) = **1.2 M**; expected 0.4-0.9 M |
| Time | per run 1,800 s limit; expected 15-30 min; 1-2 h in total |
| Success | evaluator PASS (zero scope violations, 39/39 acceptance, format, lint, typecheck, full unit suite), within cap and time, no manual intervention, correct model id, **audit not INVALID**. Fewer tokens without success is not success; FAILED and INVALID runs are kept and reported |
| Subscription | claude.ai login (plan pro) only; no Codex, no paid API, no deployment |
| Not interpreted | one run per condition is never read as a general productivity or cost effect |
| Extra, optional | a second 1-call guard check with `perCallMaxTokens` 15,000 and total 30,000 (see the guard result), if the owner wants the stop itself verified before the pilot |

Evaluator: run by the owner's process after each run on the candidate tree (`tools\evaluate.mjs` from the evidence folder); this session does not read it.
