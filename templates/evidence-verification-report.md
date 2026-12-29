# Evidence Verification Report

Task / run: `<taskId>` / `<runId>`   Commit: `<commitSha>`

Verifier status: `VERIFIED` | `FAILED` | `INSUFFICIENT_EVIDENCE` | `INTERRUPTED` | `INPUT_INVALID`   Exit code: `<n>`

Identity anchored by an expected runId and commit from outside the bundle: yes / no (if no, say so; it weakens the result)

Policy used: default / `<file>` (list any non-default settings, especially `passRequiresEvidenceKinds`)

| Claim | Reported | Recomputed by verifier | Check result |
| --- | --- | --- | --- |
|  |  |  |  |

Failure reasons (codes from the verifier result, verbatim):

Not covered by this verification: authenticity of the evidence beyond hashes, correctness of the tests themselves, free-text report content.

Completion statement: only when the status is `VERIFIED` (exit 0). Otherwise write `NOT COMPLETE` with the reasons above.
