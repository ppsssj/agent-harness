"""Review request for AH-13 Q3 U2a (written before the review call). The contract text is the implementer task text, unchanged."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import task  # noqa: E402

EVIDENCE_TEXT = (
    "deterministic checks passed on this exact tree: eslint (src), eslint (webview), tsc --noEmit, a compile of the whole project and mocha on the compiled "
    "jsxProps tests (9 passing, the implementer's 5 and the 4 of the earlier module); a hidden independent acceptance suite of 15 tests passed (15 of 15); the "
    "repository has no formatter configured"
)

REVIEW_TASK = (
    "You are reviewing a new pure TypeScript module, src/shared/jsxPropsLabel.ts, and its test src/test/jsxPropsLabel.test.ts, added to the Cogic VS Code "
    "extension (no existing file was changed). It consumes the PropsProjection of src/shared/jsxPropsProjection.ts (already in the repository). It was written "
    "against this contract:\n\n"
    + task.TASK_TEXT
    + """

Judge the change on these points and report each explicitly, with file and place for every finding:
1. Does the code satisfy every rule of the contract (candidates and the key exclusion, order, limit handling, row text and the cut at 24 characters counted in code points, variants, moreCount and moreText, unknownSpread, hasChildren, empty projection)? Look for inputs where it deviates.
2. A component used at several places can pass DIFFERENT values for the same prop. Check that the label never presents one value as if it were the only one: what exactly tells the reader that a prop has other values (variants), and is that number right for values that differ in kind but not in text? Say whether anything in the module collapses different values silently.
3. Is the input never changed (it may be frozen), is the result plain data, is it independent of the order of the sites, and are names like __proto__ and constructor handled as data?
4. Does it resolve or invent anything (identifiers evaluated, names guessed behind a spread, a value shown that the analysis did not record)?
5. Test sufficiency of the module's own test file: which behaviours of the contract are not tested, and which of them matter.

A finding is blocking only if it is a concrete defect you can point to in the code, with an input that shows it. Finish with exactly one line: VERDICT: NO_BLOCKING_FINDINGS or VERDICT: BLOCKING_FINDINGS."""
)
