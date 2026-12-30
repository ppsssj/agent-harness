"""Fixed definition of AH-11 Q3 unit 1 (pure JSX props projection). Frozen before any model run. Nothing here calls an AI."""

SCOPE = ["src/shared/jsxPropsProjection.ts"]
# New file only. The agent may also add its own test file under the test directory; the hidden acceptance test is separate and is never shown.
SCOPE_NEW_TESTS = ["src/test/jsxPropsProjection.test.ts"]
CONTEXT_FILES = ["src/shared/protocol.ts", "src/webview/Inspector.tsx", "src/analyzer/analyze.ts"]
CONTEXT_RANGES = {"src/analyzer/analyze.ts": (2880, 2960)}
CHECKS = ("format", "lint", "typecheck", "unit-tests")
ACCEPTANCE_TESTS = 15
ACCEPTANCE_FILE = "zzAcceptanceQ3U1.test.ts"
TASK_ID = "ah11-q3u1-props-projection"
RUN_PREFIX = "ah11q3u1"
MAX_AGENT_CALLS = 2  # 1 implementation + at most 1 retry; the review is a separate call counted in the pre-run report
TOKEN_CAP_KNOWN = 170_000
GROUP_SECONDS = 600

TASK_TEXT = """Task: create the new file src/shared/jsxPropsProjection.ts. It is a pure module (no imports except types from ./protocol, no vscode, DOM, React or filesystem access) that summarizes the props passed at the use sites of one JSX component relation, so that the graph and the Inspector can show the same names and values. Do not modify any existing file. You may add one test file src/test/jsxPropsProjection.test.ts (mocha tdd style, like the other tests there). TypeScript strict; follow the code style (Prettier, ESLint) of the neighbouring files in src/shared.

Input types (already in ./protocol, do not redefine them): JsxSite { file, line, column, props: JsxProp[], spreads: { expression: string; names: string[] | null }[], children: { count: number } | null, propsParameter }; JsxProp { name, valueKind: JsxPropValueKind, valueText?: string, delivered, receivedAs: string | null }.

Export exactly these:

1. formatPropValue(kind: JsxPropValueKind, text: string | undefined): string. Shows a value as the source text says, never evaluated or resolved. kind "boolean-shorthand" gives "true" (text is ignored). If text is undefined or empty (and the kind is not boolean-shorthand) it gives "(value text not recorded)". kind "string" and "number" give the text unchanged. "identifier" and "expression" give the text wrapped in braces: {text}. "jsx" gives {text} when the text starts with "<", otherwise the text unchanged. Any other kind gives the text unchanged.

2. projectJsxProps(sites: readonly JsxSite[]): PropsProjection, with the exported interfaces
   PropsValueSummary { kind: JsxPropValueKind; display: string; sites: number }
   PropsProjectionEntry { name: string; passedAtSites: number; delivered: JsxProp["delivered"]; receivedAs: string | null; values: PropsValueSummary[] }
   PropsSpreadSummary { expression: string; names: string[] | null; sites: number }
   PropsProjection { siteCount: number; props: PropsProjectionEntry[]; spreads: PropsSpreadSummary[]; childrenSites: number; complete: boolean }

Rules:
- siteCount is the number of sites given, also those with no props. childrenSites is the number of sites whose children is not null.
- One entry per distinct prop name, sorted by name in plain UTF-16 code unit order (not locale order). passedAtSites is the number of sites that pass this prop explicitly. delivered is taken from the first site (in the site order below) that passes the prop.
- values lists the distinct values of that prop. Two values are the same only if kind AND display are both equal. Each value counts the sites that pass it. Order: more sites first, then by display in code unit order.
- receivedAs is the first non-null receivedAs, looking at the sites in site order; null if no site reports one. Site order is: file (code unit order), then line, then column. The result must not depend on the order of the input array, and the input array and its objects must not be changed (they may be frozen).
- spreads lists the distinct spreads (same expression and same names, or both unknown) with the number of sites having them, sorted by expression (code unit order), then more sites first. A spread with names null is unknown: it is never turned into props, and it makes complete false. A spread with known names is listed apart from the explicit props and keeps complete true. complete is true when no spread of unknown content exists (also for an empty site list).
- Prop names such as __proto__, constructor or toString are ordinary data: do not use plain objects as maps in a way that loses or reorders them, and never change Object.prototype.
- The result is plain data (it survives JSON.stringify and parse unchanged); no undefined fields, no functions, no classes.
- An empty site list gives { siteCount: 0, props: [], spreads: [], childrenSites: 0, complete: true }.

Do not resolve identifiers, do not guess names behind a spread, do not add fields. The checks (format, lint, typecheck, the unit tests) are run for you by ordinary programs; you cannot run them yourself. Reply with one short line: what you added."""
