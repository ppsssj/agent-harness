# AH-13: an optional heavy check that is not approved is NOT_RUN, it does not fail the run

## Problem (observed in the Q3 U2a run)

The Cogic profile listed a heavy check (`host-tests`, the real VS Code suite) that was not among its required checks. A heavy command raises an approval gate on every run; the owner's answer "no" ended the whole run `FAILED` (`APPROVAL_DENIED:heavy_host_test`), after the paid implementation call, before the checks or the review could run. The workaround of removing the check from the profile hides a check the owner may want on another day.

## Contract after the change

| Situation | Result |
| --- | --- |
| heavy check **required** by the profile (`evidence.requiredChecks`), approved | runs and decides |
| required, denied | run `FAILED` `APPROVAL_DENIED:heavy_host_test` (unchanged: a required check that cannot be judged stops the run) |
| required, no answer | run pauses `APPROVAL_REQUIRED` (unchanged) |
| heavy check **not required**, approved | runs, its status is recorded; it does not decide the verdict |
| not required, **denied** | the check is `NOT_RUN` with reason `APPROVAL_DENIED`; ledger event `optional_check_not_run`; the run goes on; the required checks still decide |
| not required, no answer | run pauses and asks; it is never skipped silently |
| owner cancels the run | cancellation, a different path; it is never recorded as a denial |
| a host call (`host_run`) denied | `FAILED` (unchanged; the request is not optional) |

How: the request for a not-required check carries `"optional": true` in its body (so in its digest); the `APPROVAL_REQUIRED` handler lets a denied optional request continue instead of failing; `gate_optional` returns GRANTED, DENIED or paused; the runner names the reason (`APPROVAL_DENIED` against `APPROVAL_REQUIRED`). A `NOT_RUN` check is never a pass: the tests include a denied optional check next to a failing required check, and the run does not complete.

## Evidence

`tests/python/test_approval_policy.py`, 9 tests (offline, fake hosts): pause, deny, grant, deny with a failing required check, a granted failing optional check, required denied, required granted, cancel versus denial, the runner's reason. On unmodified `main` 3 of them fail or error (the ones about the new behaviour); the others describe behaviour that did not change. 5 new mutants, all killed.

## Not done

The profile keeps working as before: a profile that wants a check to be mandatory lists it in the required checks. There is no per-command `optional` flag in the profile: "required" already says it. Nothing about Cogic product code changed.
