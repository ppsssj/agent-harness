// Hidden acceptance test for AH-13 Q3 unit 2a (pure props label summary for the detail zoom). NOT shown to any agent.
// Copied into the finished clone as src/test/zzAcceptanceQ3U2a.test.ts, compiled outside the clone and run once with mocha (tdd), then removed.
// All numbers (3 rows, 24 characters, the "+N more" wording) are PROVISIONAL design values pending the owner's review of the real screen.
import * as assert from "assert";
import { projectJsxProps, type PropsProjection } from "../shared/jsxPropsProjection";
import { propsLabelFrom } from "../shared/jsxPropsLabel";
import type { JsxProp, JsxSite } from "../shared/protocol";

function prop(name: string, valueKind: JsxProp["valueKind"], valueText?: string, delivered: JsxProp["delivered"] = "yes", receivedAs: string | null = null): JsxProp {
  return { name, valueKind, ...(valueText !== undefined ? { valueText } : {}), delivered, receivedAs };
}
function site(line: number, props: JsxProp[], extra: Partial<JsxSite> = {}): JsxSite {
  return { file: "src/App.tsx", line, column: 5, props, spreads: [], children: null, propsParameter: "props", ...extra };
}
function deepFreeze<T>(value: T): T {
  if (value && typeof value === "object") {
    Object.freeze(value);
    for (const inner of Object.values(value as Record<string, unknown>)) {
      deepFreeze(inner);
    }
  }
  return value;
}
const num = (name: string) => prop(name, "number", "1");

suite("Q3 U2a: props label summary", () => {
  test("an empty projection gives an empty, complete label", () => {
    assert.deepStrictEqual(propsLabelFrom(projectJsxProps([])), { siteCount: 0, rows: [], moreCount: 0, moreText: null, unknownSpread: false, hasChildren: false });
  });

  test("up to three props are all shown and nothing is said about more", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [num("a"), num("b"), num("c")])]));
    assert.strictEqual(label.rows.length, 3);
    assert.strictEqual(label.moreCount, 0);
    assert.strictEqual(label.moreText, null);
    assert.strictEqual(label.siteCount, 1);
  });

  test("more than three props: three rows and an exact +N more", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [num("a"), num("b"), num("c"), num("d"), num("e")])]));
    assert.strictEqual(label.rows.length, 3);
    assert.strictEqual(label.moreCount, 2);
    assert.strictEqual(label.moreText, "+2 more");
    assert.strictEqual(propsLabelFrom(projectJsxProps([site(1, [num("a"), num("b"), num("c"), num("d")])])).moreText, "+1 more");  // no plural rule
  });

  test("rows are the props passed at the most sites first, ties by name in code unit order", () => {
    const sites = [
      site(1, [num("a"), num("b"), num("c"), num("d"), num("e")]),
      site(2, [num("b"), num("c"), num("d")]),
      site(3, [num("b"), num("d")]),
    ];
    const label = propsLabelFrom(projectJsxProps(sites));
    assert.deepStrictEqual(label.rows.map((r) => r.name), ["b", "d", "c"]);  // 3, 3, 2 sites; a and e (1 site) are the two hidden ones
    assert.strictEqual(label.moreCount, 2);
    const upper = propsLabelFrom(projectJsxProps([site(1, [num("a"), num("B"), num("c")])]));
    assert.deepStrictEqual(upper.rows.map((r) => r.name), ["B", "a", "c"]);  // "B" sorts before "a" in code unit order, not in locale order
  });

  test("a React key is not a prop the component receives: never a row and never counted", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [prop("key", "string", '"k"', "no"), num("a"), num("b"), num("c"), num("d")])]));
    assert.ok(!label.rows.some((r) => r.name === "key"));
    assert.strictEqual(label.moreCount, 1);  // d only
    const refOnly = propsLabelFrom(projectJsxProps([site(1, [prop("ref", "identifier", "r", "react-version-dependent")])]));
    assert.deepStrictEqual(refOnly.rows.map((r) => r.name), ["ref"]);  // delivered only in some React versions: still shown
  });

  test("a row reads name=value as the source wrote it, never a resolved value", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [prop("title", "string", '"Hi"'), prop("count", "identifier", "n"), prop("disabled", "boolean-shorthand"), prop("data", "expression")])]), 10);
    const text = Object.fromEntries(label.rows.map((r) => [r.name, r.text]));
    assert.deepStrictEqual({ ...text, data: undefined }, { count: "count={n}", data: undefined, disabled: "disabled=true", title: 'title="Hi"' });
    const data = label.rows.find((r) => r.name === "data");
    assert.strictEqual(data?.fullText, "data=(value text not recorded)");  // an unrecorded text is marked, never invented; 30 characters, so the graph row is cut
    assert.strictEqual(data?.truncated, true);
    assert.ok(label.rows.filter((r) => r.name !== "data").every((r) => r.fullText === r.text && r.truncated === false));
  });

  test("a prop with different values at different sites shows the most common one and counts the others", () => {
    const sites = [site(1, [prop("v", "string", '"a"')]), site(2, [prop("v", "string", '"b"')]), site(3, [prop("v", "string", '"b"')]), site(4, [prop("v", "number", "7")])];
    const row = propsLabelFrom(projectJsxProps(sites)).rows[0];
    assert.strictEqual(row.text, 'v="b"');
    assert.strictEqual(row.variants, 2);
    const single = propsLabelFrom(projectJsxProps([site(1, [num("a")])])).rows[0];
    assert.strictEqual(single.variants, 0);
  });

  test("long values are cut at 24 characters with an ellipsis; the full text is kept", () => {
    const exactly = "x".repeat(24 - "v=".length);
    const kept = propsLabelFrom(projectJsxProps([site(1, [prop("v", "identifier", "q".repeat(100))])])).rows[0];
    assert.strictEqual([...kept.text].length, 24);
    assert.ok(kept.text.endsWith("…"));
    assert.strictEqual(kept.truncated, true);
    assert.strictEqual(kept.fullText, "v={" + "q".repeat(100) + "}");
    const boundary = propsLabelFrom(projectJsxProps([site(1, [prop("v", "string", exactly)])])).rows[0];
    assert.strictEqual([...boundary.text].length, 24);
    assert.strictEqual(boundary.truncated, false);  // exactly 24: untouched
    assert.strictEqual(boundary.text, "v=" + exactly);
  });

  test("the cut counts characters, not UTF-16 units: no broken surrogate pair, Korean text counts one each", () => {
    const emoji = propsLabelFrom(projectJsxProps([site(1, [prop("v", "string", "😀".repeat(40))])])).rows[0];
    assert.strictEqual([...emoji.text].length, 24);
    assert.ok(!/[\ud800-\udbff]$|^[\udc00-\udfff]/.test(emoji.text.slice(0, -1)));
    const korean = propsLabelFrom(projectJsxProps([site(1, [prop("v", "string", "가".repeat(30))])])).rows[0];
    assert.strictEqual([...korean.text].length, 24);
    assert.strictEqual(korean.text, "v=" + "가".repeat(21) + "…");
  });

  test("the row limit is a parameter: 0, 1, 2 and a large value; anything invalid means the default 3", () => {
    const sites = [site(1, [num("a"), num("b"), num("c"), num("d"), num("e")])];
    const projection = projectJsxProps(sites);
    assert.deepStrictEqual([0, 1, 2, 4, 50].map((n) => propsLabelFrom(projection, n).rows.length), [0, 1, 2, 4, 5]);
    assert.strictEqual(propsLabelFrom(projection, 0).moreCount, 5);
    assert.strictEqual(propsLabelFrom(projection, 0).moreText, "+5 more");
    assert.strictEqual(propsLabelFrom(projection, 50).moreText, null);
    for (const bad of [Number.NaN, -1, 2.5, Number.POSITIVE_INFINITY]) {
      assert.strictEqual(propsLabelFrom(projection, bad).rows.length, 3, String(bad));
    }
  });

  test("a spread of unknown content is flagged and never turned into rows; a known spread is not a flag", () => {
    const unknown = propsLabelFrom(projectJsxProps([site(1, [num("a")], { spreads: [{ expression: "rest", names: null }] })]));
    assert.strictEqual(unknown.unknownSpread, true);
    assert.deepStrictEqual(unknown.rows.map((r) => r.name), ["a"]);
    const known = propsLabelFrom(projectJsxProps([site(1, [num("a")], { spreads: [{ expression: "{ b: 1 }", names: ["b"] }] })]));
    assert.strictEqual(known.unknownSpread, false);
    assert.deepStrictEqual(known.rows.map((r) => r.name), ["a"]);  // the names behind a known spread are not props passed explicitly here
  });

  test("a spread that is the only thing at a site still gives a label that says so", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [], { spreads: [{ expression: "rest", names: null }] })]));
    assert.deepStrictEqual(label, { siteCount: 1, rows: [], moreCount: 0, moreText: null, unknownSpread: true, hasChildren: false });
  });

  test("children are reported as a flag, not as a prop row", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [num("a")], { children: { count: 2 } })]));
    assert.strictEqual(label.hasChildren, true);
    assert.deepStrictEqual(label.rows.map((r) => r.name), ["a"]);
    assert.strictEqual(propsLabelFrom(projectJsxProps([site(1, [num("a")])])).hasChildren, false);
  });

  test("the input is not changed, the result is plain data, and the result does not depend on the order of the sites", () => {
    const sites = [
      site(3, [num("z"), prop("a", "string", '"q"')], { spreads: [{ expression: "s", names: null }] }),
      site(1, [prop("a", "string", '"p"'), num("m")]),
      { ...site(2, [prop("a", "string", '"q"')]), file: "src/B.tsx" },
    ];
    const frozen = deepFreeze(JSON.parse(JSON.stringify(sites)) as JsxSite[]);
    const projection: PropsProjection = deepFreeze(JSON.parse(JSON.stringify(projectJsxProps(frozen))));
    const forward = propsLabelFrom(projection);
    assert.deepStrictEqual(propsLabelFrom(projectJsxProps([...frozen].reverse())), forward);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(forward)), forward);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(projection)), projectJsxProps(frozen));
  });

  test("prop names that look like object internals are ordinary data", () => {
    const label = propsLabelFrom(projectJsxProps([site(1, [prop("__proto__", "string", '"x"'), prop("constructor", "number", "1"), prop("toString", "identifier", "t")])]));
    assert.deepStrictEqual(label.rows.map((r) => r.name), ["__proto__", "constructor", "toString"]);
    assert.strictEqual(({} as Record<string, unknown>).polluted, undefined);
  });
});
