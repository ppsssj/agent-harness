---
name: root-cause
description: Use when investigating a bug, regression, failing test or unexpected runtime behavior. Reproduce the symptom, gather evidence, establish the cause before patching, then make the smallest fix with regression protection and fresh verification.
---

# Root cause

1. **Symptom and reproduction.** State the exact symptom, the expected behavior and how to reproduce it (command, input, version). If it cannot be reproduced, say so and keep every conclusion labeled as a hypothesis.
2. **Evidence.** Read the actual error, logs and the code path involved; trace control and data flow. Prefer running something to guessing.
3. **Hypotheses.** List the few plausible causes and test each one; discard what the evidence rules out.
4. **Cause before fix.** Do not patch until the cause is established. A cause that is only inferred is reported as inferred, never as proven. In an emergency a mitigation may come first if it is labeled as a mitigation, reversible where possible, and diagnosis continues.
5. **Minimal fix and regression protection.** Change the smallest thing that removes the cause. Add or point to a test that fails without the fix. No unrelated cleanup.
6. **Verify.** Run the focused check, then the broader relevant checks, and report their fresh results.

Report (short; use the section names only when the bug is non-trivial): Symptom, Reproduction, Evidence, Root cause (proven / inferred), Fix, Regression protection, Verification, Remaining risk.
