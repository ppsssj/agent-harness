"""Review request for AH-12 Q3 U1 (written before the review call). The contract text is the implementer task text, unchanged."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import task  # noqa: E402

EVIDENCE_TEXT = (
    "deterministic checks passed on this exact tree: eslint (src), tsc --noEmit, the implementer's own 4 tests, and a hidden independent acceptance suite "
    "of 15 tests (15 of 15); the repository has no formatter configured"
)

REVIEW_TASK = (
    "You are reviewing a new pure TypeScript module, src/shared/jsxPropsProjection.ts, and its test src/test/jsxPropsProjection.test.ts, added to the Cogic "
    "VS Code extension (no existing file was changed). It was written against this contract:\n\n"
    + task.TASK_TEXT
    + """

Judge the change on these points and report each explicitly, with file and place for every finding:
1. Does the code satisfy every rule of the contract (value formatting, name and value ordering in UTF-16 code unit order, passedAtSites, receivedAs from the first site in file/line/column order, spreads, complete, siteCount, childrenSites, empty input)? Look for inputs where it deviates.
2. Is the result independent of input order, and is the input never mutated? Are names like __proto__ and constructor handled as data?
3. Does it resolve or invent anything (identifiers evaluated, names guessed behind an unknown spread, extra fields)?
4. Are there behaviours beyond the contract that could surprise a caller (for example how a site that repeats the same prop name is counted)? Say whether each is a defect or a harmless choice.
5. Test sufficiency of the module's own test file.

A finding is blocking only if it is a concrete defect you can point to in the code, with an input that shows it. Finish with exactly one line: VERDICT: NO_BLOCKING_FINDINGS or VERDICT: BLOCKING_FINDINGS."""
)
