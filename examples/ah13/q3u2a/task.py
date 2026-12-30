"""Fixed definition of AH-13 Q3 unit 2a (pure props label summary). Written before any model run. Nothing here calls an AI.

Every number in the contract (3 rows, 24 characters, the "+N more" wording) is a PROVISIONAL design value: the owner reviews the real screen before it is final.
"""

SCOPE = ["src/shared/jsxPropsLabel.ts"]
SCOPE_NEW_TESTS = ["src/test/jsxPropsLabel.test.ts"]
# The paths exist in the Cogic development branch after the merge of PR #118 (U1). AH-12 listed a wrong Inspector path; these are verified by the controller's preflight.
CONTEXT_FILES = ["src/shared/jsxPropsProjection.ts", "src/shared/traceSteps.ts"]  # graphMerge.ts has NUL bytes and is refused by the pack (AH-12 erratum)
CHECKS = ("lint", "lint-webview", "typecheck", "compile-q3", "unit-tests")  # no format check: Cogic has no formatter
ACCEPTANCE_TESTS = 15
ACCEPTANCE_FILE = "zzAcceptanceQ3U2a.test.ts"
TASK_ID = "ah13-q3u2a-props-label"
RUN_PREFIX = "ah13q3u2a"
MAX_AGENT_CALLS = 2  # 1 implementation + at most 1 retry; the review is a separate call
TOKEN_CAP_KNOWN = 170_000
GROUP_SECONDS = 600

TASK_TEXT = """Task: create the new file src/shared/jsxPropsLabel.ts. It is a pure module (imports only types from ./protocol and ./jsxPropsProjection; no vscode, DOM, React, PixiJS or filesystem access) that turns the PropsProjection of one JSX component relation (already written in ./jsxPropsProjection, do not change it) into the few rows that a graph label shows at the detail zoom level, so that both renderers can draw the same text. Do not modify any existing file. You may add one test file src/test/jsxPropsLabel.test.ts (mocha tdd style, like the other tests there). TypeScript strict; follow the code style (ESLint) of the neighbouring files in src/shared. All numbers below are provisional design values and must be named constants, not scattered literals.

Export exactly these:

1. const DEFAULT_PROPS_LABEL_LIMIT = 3 and const PROPS_LABEL_ROW_CHARS = 24.

2. interface PropsLabelRow { name: string; text: string; fullText: string; truncated: boolean; variants: number }
   interface PropsLabel { siteCount: number; rows: PropsLabelRow[]; moreCount: number; moreText: string | null; unknownSpread: boolean; hasChildren: boolean }

3. propsLabelFrom(projection: PropsProjection, limit: number = DEFAULT_PROPS_LABEL_LIMIT): PropsLabel

Rules:
- Candidates are the projection's props whose delivered is not "no" (a React key is not a prop the component receives: it is never a row and never counted). A prop with delivered "react-version-dependent" is a candidate.
- Order of the candidates: more passedAtSites first, then name in plain UTF-16 code unit order (not locale order). The first `limit` candidates become rows; moreCount is the number of candidates left out; moreText is "+N more" with N = moreCount (exactly that wording, for N = 1 too) and null when moreCount is 0.
- limit: an integer >= 0 is used as given (0 shows no rows). Anything else (NaN, a negative number, a fraction, Infinity) means DEFAULT_PROPS_LABEL_LIMIT.
- A row: name is the prop name. fullText is `name=` followed by the display text of the prop's FIRST value in the projection (the most common value, as the projection already orders them). text is fullText unless it is longer than PROPS_LABEL_ROW_CHARS characters; then text is its first PROPS_LABEL_ROW_CHARS - 1 characters followed by one "…" (so text has exactly PROPS_LABEL_ROW_CHARS characters) and truncated is true; otherwise truncated is false. Count characters (code points), not UTF-16 units: never cut a surrogate pair, and a Korean syllable counts as one. variants is the number of other distinct values the prop has (values.length - 1).
- siteCount is the projection's siteCount. unknownSpread is true exactly when the projection is not complete (a spread of unknown content exists). hasChildren is true when the projection's childrenSites is greater than 0. Names behind a known spread are not rows. Nothing is resolved or invented.
- The projection and its objects must not be changed (they may be frozen). The result is plain data (it survives JSON.stringify and parse unchanged) and depends only on the projection and the limit. Prop names such as __proto__, constructor or toString are ordinary data and must not change Object.prototype.
- An empty projection gives { siteCount: 0, rows: [], moreCount: 0, moreText: null, unknownSpread: false, hasChildren: false }.

The checks (lint, typecheck, compile, the unit tests) are run for you by ordinary programs; you cannot run them yourself. Reply with one short line: what you added."""
