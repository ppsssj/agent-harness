# AH-13: configuration errors are found before the AI call and are never retried as code errors

The AH-12 workflow ended FAILED and spent 38,573 tokens on a retry that could not help, because a path in the verification profile was corrupted. The AH-12 record is unchanged (the run stays FAILED; see [AH_12_Q3U1_RESULTS.md](AH_12_Q3U1_RESULTS.md)). This document is the root-cause analysis and the change that follows. No model was called for it.

## Where the control characters came from (reproduced stage by stage)

Evidence: `tests/python/test_preflight.py`, class `StageReproductionTests`; the stored AH-12 profile `examples/ah12/results/profile-v0.2.0-as-run.json`.

| Stage | Result | Verdict |
| --- | --- | --- |
| 1. Authoring: the profile was produced by a Python script. A path string literal with a single backslash before `a` and `b` (`"C:\\dev\\harness-runs\ah12-q3u1\build"`) is a valid Python string containing a BEL (0x07) and a BACKSPACE (0x08) | the corrupted value exists here | **where it was created** |
| 2. JSON serialisation | writes `\u0007` and `\b` exactly as given | faithful |
| 3. JSON deserialisation (`jsonutil.loads`) | returns the same two characters | faithful |
| 4. argv construction and the process call (`subprocess.Popen`, no shell) | the child program receives a BEL and a BACKSPACE (`repr(sys.argv[1])` shows `\x07`, `\x08`) | faithful |
| 5. The tools (`tsc`, `mocha`) | printed paths with the characters dropped or acting as control codes (`C:/dev/harness-runsh12-q3u1uild`) | consequence |

What was missing: the loader accepted any argv element without NUL, CR or LF, so a BEL, BACKSPACE or TAB passed validation. Nothing checked the commands before the first AI call, and the controller treated every failed check as a code failure. Template substitution does not exist in profiles (the only token is `{files}` in fixers), so it is not a stage. I could not establish why the script text differed from what I intended to write; the stored profile is the evidence of the result, not of the cause in the authoring step.

## What changed (harness branch, no product code)

1. **Loader.** `runner.validate_commands` (and the fixer validation) refuse any C0 control character or DEL in an argv element or `cwd`. The message names the element, the characters (`BEL (from \a)`, `BACKSPACE (from \b)`, ...), shows the text with the characters made visible, and says what usually causes it. **Backslashes are not forbidden**: `C:\dev\harness-runs\ah12-q3u1\build` (as two characters each), forward-slash paths, paths with spaces, Korean text and POSIX paths load unchanged (tested).
2. **Preflight before any AI call.** `Controller.preflight` runs in `run()` before the ledger exists. It checks each verification command for: executable found (`EXECUTABLE_NOT_FOUND`), working directory is a directory inside the project (`CWD_NOT_A_DIRECTORY`, `CWD_OUTSIDE_PROJECT`), no characters a `.cmd` shim would re-parse (`UNSAFE_ARGUMENTS`); and the context pack: every listed file exists (`CONTEXT_FILE_MISSING`, a file the step is meant to create is allowed to be missing), is not cut (`CONTEXT_FILE_TRUNCATED`: name a line range `path:first-last` or raise the limit), fits (`CONTEXT_PACK_SIZE_LIMIT`) and is usable (`CONTEXT_FILE_UNUSABLE`). A finding gives a refusal `PREFLIGHT_FAILED` with the list; **no ledger, no host call**. A sensitive name (`.env`) is still skipped by design and is not an error. The AH-11 task definition listed an Inspector path that does not exist and a 119 KB file (the AH-12 run replaced them by hand); this check refuses both.
3. **No implementer retry for a check that could not start.** If the latest checks contain a reason the runner itself decided (`EXECUTABLE_NOT_FOUND`, `SPAWN_FAILED:*`), the run ends `FAILED` with `CHECK_CONFIGURATION_ERROR` and the check ids, and the retry is not spent.
4. **Unclassifiable failures stay unclassified.** A failure whose output matches no known class keeps the class `UNKNOWN` in the retry feedback; it is neither declared a configuration error nor hidden. A real code failure (a compile error in product code) is retried as before. Nothing is skipped to make a run complete: a FAILED run stays FAILED (tested).
5. **A real defect found by the tests:** when a program could not be started, the runner crashed with `FileNotFoundError` while registering the logs it never wrote, which would have taken the controller down with it. It now writes the spawn error to the stderr log and fails the check cleanly.

## Before and after (the same synthetic tests on `main` and on the branch)

20 tests in `test_preflight.py` (1 skipped without symlink permission). On unmodified `main` the new tests report 9 failures and 10 errors (counted per sub-case; many errors are only because `preflight_commands` and `preflight` do not exist there, so they show that the check is absent, not what `main` did instead); the stage tests, which describe facts about Python and JSON, pass on both. On the branch: all pass.

| Case | Before | After |
| --- | --- | --- |
| argv with BEL, BACKSPACE, TAB, LF, CR, NUL, ESC, DEL | accepted except NUL, CR, LF | refused at load, explained |
| normal Windows path, Linux path, path with spaces and Korean | accepted | accepted (unchanged) |
| missing executable | no check before the first call (the checks report it only afterwards) | `PREFLIGHT_FAILED`, 0 calls, no ledger |
| missing working directory | no check before the first call | `PREFLIGHT_FAILED`, 0 calls |
| missing / cut / oversized context file | no check before the first call (the pack records what it left out) | `PREFLIGHT_FAILED`, 0 calls |
| program that cannot be started | controller crashes (`FileNotFoundError`) | one call, no retry, `FAILED` with `CHECK_CONFIGURATION_ERROR` |
| real code failure | retried once | retried once (unchanged) |
| failure with no recognisable cause | retried once | retried once, class `UNKNOWN`, not blamed on anyone |

Mutation check: 162 mutants, 161 killed. The 10 mutants added for this change are all killed. The one survivor, `symlink check removed`, is the known local one (this Windows account cannot create symlinks, so its tests are skipped); Linux CI kills it.

## What this does not do

It cannot know that an argument is a path or that a path is wrong: a path that is well-formed but points at the wrong directory still passes the preflight and fails the check. That failure is retried as an ordinary failure (and its class is `UNKNOWN`), exactly the situation the policy refuses to decide on without evidence. A cheaper guard for it (running the unchanged tree through the commands first) was not added: a baseline legitimately fails when the new tests do not exist yet.

## Effect on the earlier freezes (recorded, not re-frozen)

`examples/ah11/q3u1/FREEZE.json` lists `tools/agent_harness/runner.py` (the Mocha parser). This change edits that file on purpose, so `freeze.py --check` of AH-11 now reports `CHANGED tools/agent_harness/runner.py`. The AH-12 run used the runner exactly as frozen (the check passed immediately before it, see `docs/AH_12_Q3U1_RESULTS.md`); the freeze is **not** re-written, because a freeze describes the state at its date. The AH-13 freeze (`examples/ah13/q3u2a/FREEZE.json`) covers the runner and controller as changed here.
