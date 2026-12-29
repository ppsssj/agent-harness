// Hidden acceptance test for AH-11 Q3 unit 1 (pure JSX props projection). NOT shown to any agent.
// Copied into the finished clone as src/test/zzAcceptanceQ3U1.test.ts, compiled outside the clone and run once with mocha (tdd), then removed.
import * as assert from "assert";
import { formatPropValue, projectJsxProps } from "../shared/jsxPropsProjection";
import type { JsxProp, JsxSite } from "../shared/protocol";

function prop(name: string, valueKind: JsxProp["valueKind"], valueText?: string, receivedAs: string | null = null, delivered: JsxProp["delivered"] = "yes"): JsxProp {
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

suite("Q3 U1: JSX props projection", () => {
  test("no use site gives an empty, complete projection", () => {
    assert.deepStrictEqual(projectJsxProps([]), { siteCount: 0, props: [], spreads: [], childrenSites: 0, complete: true });
  });

  test("values are shown as the source text says, never evaluated", () => {
    assert.strictEqual(formatPropValue("string", '"hello"'), '"hello"');
    assert.strictEqual(formatPropValue("number", "42"), "42");
    assert.strictEqual(formatPropValue("boolean-shorthand", undefined), "true");
    assert.strictEqual(formatPropValue("identifier", "count"), "{count}");
    assert.strictEqual(formatPropValue("expression", "a + b"), "{a + b}");
    assert.strictEqual(formatPropValue("jsx", "<Icon />"), "{<Icon />}");
    assert.strictEqual(formatPropValue("identifier", undefined), "(value text not recorded)");
    assert.strictEqual(formatPropValue("expression", ""), "(value text not recorded)");
  });

  test("one site: names sorted, receivedAs and delivered kept, one value each", () => {
    const projection = projectJsxProps([
      site(10, [prop("title", "string", '"Hi"', "title"), prop("count", "identifier", "n", "count"), prop("key", "string", '"k"', null, "no"), prop("ref", "identifier", "r", "ref", "react-version-dependent")]),
    ]);
    assert.deepStrictEqual(projection.props.map((p) => p.name), ["count", "key", "ref", "title"]);
    const key = projection.props.find((p) => p.name === "key");
    assert.deepStrictEqual([key?.delivered, key?.receivedAs], ["no", null]);
    assert.strictEqual(projection.props.find((p) => p.name === "ref")?.delivered, "react-version-dependent");
    const count = projection.props.find((p) => p.name === "count");
    assert.deepStrictEqual(count, { name: "count", passedAtSites: 1, delivered: "yes", receivedAs: "count", values: [{ kind: "identifier", display: "{n}", sites: 1 }] });
    assert.strictEqual(projection.siteCount, 1);
    assert.strictEqual(projection.complete, true);
  });

  test("several sites: distinct values with their site counts, passedAtSites below siteCount when a site omits the prop", () => {
    const projection = projectJsxProps([
      site(1, [prop("label", "string", '"A"', "label")]),
      site(2, [prop("label", "string", '"B"', "label"), prop("size", "number", "3", "size")]),
      site(3, [prop("label", "string", '"A"', "label")]),
    ]);
    const label = projection.props.find((p) => p.name === "label");
    assert.strictEqual(label?.passedAtSites, 3);
    assert.deepStrictEqual(label?.values, [
      { kind: "string", display: '"A"', sites: 2 },
      { kind: "string", display: '"B"', sites: 1 },
    ]);
    const size = projection.props.find((p) => p.name === "size");
    assert.strictEqual(size?.passedAtSites, 1);
    assert.strictEqual(projection.siteCount, 3);
  });

  test("the same text with a different kind is not merged", () => {
    const projection = projectJsxProps([site(1, [prop("v", "identifier", "x")]), site(2, [prop("v", "expression", "x")])]);
    assert.strictEqual(projection.props[0]?.values.length, 2);
  });

  test("receivedAs is the first non-null report, null when no site reports one", () => {
    const projection = projectJsxProps([site(1, [prop("a", "string", '"x"', null), prop("b", "string", '"x"', null)]), site(2, [prop("a", "string", '"x"', "props.a")])]);
    assert.strictEqual(projection.props.find((p) => p.name === "a")?.receivedAs, "props.a");
    assert.strictEqual(projection.props.find((p) => p.name === "b")?.receivedAs, null);
  });

  test("when sites report different receivedAs, the first site in file and line order wins, whatever the input order", () => {
    const first = site(5, [prop("a", "string", '"x"', "props.a")]);
    const second = site(9, [prop("a", "string", '"x"', "props.other")]);
    assert.strictEqual(projectJsxProps([first, second]).props[0]?.receivedAs, "props.a");
    assert.strictEqual(projectJsxProps([second, first]).props[0]?.receivedAs, "props.a");
    const inB = { ...site(1, [prop("a", "string", '"x"', "props.fromB")]), file: "src/B.tsx" };
    const inA = { ...site(9, [prop("a", "string", '"x"', "props.fromA")]), file: "src/A.tsx" };
    assert.strictEqual(projectJsxProps([inB, inA]).props[0]?.receivedAs, "props.fromA");  // files first, then lines
  });

  test("passedAtSites counts the sites that pass the prop, also when they all pass the same value", () => {
    const projection = projectJsxProps([site(1, [prop("v", "number", "1")]), site(2, [prop("v", "number", "1")]), site(3, [prop("v", "number", "1")]), site(4, [])]);
    const entry = projection.props[0];
    assert.strictEqual(entry?.passedAtSites, 3);
    assert.deepStrictEqual(entry?.values, [{ kind: "number", display: "1", sites: 3 }]);
    assert.strictEqual(projection.siteCount, 4);
  });

  test("a spread of unknown content makes the projection incomplete and is never turned into props", () => {
    const projection = projectJsxProps([
      site(1, [prop("a", "string", '"x"')], { spreads: [{ expression: "rest", names: null }] }),
      site(2, [prop("a", "string", '"x"')], { spreads: [{ expression: "rest", names: null }] }),
    ]);
    assert.strictEqual(projection.complete, false);
    assert.deepStrictEqual(projection.props.map((p) => p.name), ["a"]);
    assert.deepStrictEqual(projection.spreads, [{ expression: "rest", names: null, sites: 2 }]);
  });

  test("a spread with known names stays complete and is listed apart from the explicit props", () => {
    const projection = projectJsxProps([site(1, [prop("a", "string", '"x"')], { spreads: [{ expression: "{ b: 1, c }", names: ["b", "c"] }] })]);
    assert.strictEqual(projection.complete, true);
    assert.deepStrictEqual(projection.props.map((p) => p.name), ["a"]);
    assert.deepStrictEqual(projection.spreads, [{ expression: "{ b: 1, c }", names: ["b", "c"], sites: 1 }]);
  });

  test("children are counted per site, and an empty site list entry with no props still counts as a site", () => {
    const projection = projectJsxProps([site(1, [], { children: { count: 2 } }), site(2, []), site(3, [], { children: { count: 1 } })]);
    assert.strictEqual(projection.siteCount, 3);
    assert.strictEqual(projection.childrenSites, 2);
  });

  test("the result does not depend on the order of the sites, and the input is not changed", () => {
    const sites = [
      site(3, [prop("z", "number", "1"), prop("a", "string", '"q"')], { spreads: [{ expression: "s", names: null }] }),
      site(1, [prop("a", "string", '"p"')]),
      { ...site(2, [prop("a", "string", '"q"')]), file: "src/B.tsx" },
    ];
    const frozen = deepFreeze(JSON.parse(JSON.stringify(sites)) as JsxSite[]);
    const forward = projectJsxProps(frozen);
    const backward = projectJsxProps([...frozen].reverse());
    assert.deepStrictEqual(forward, backward);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(frozen)), sites);
  });

  test("value order: more sites first, then by text; and the result is plain data", () => {
    const projection = projectJsxProps([site(1, [prop("v", "string", '"b"')]), site(2, [prop("v", "string", '"a"')]), site(3, [prop("v", "string", '"b"')]), site(4, [prop("v", "string", '"c"')])]);
    assert.deepStrictEqual(projection.props[0]?.values.map((v) => v.display), ['"b"', '"a"', '"c"']);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(projection)), projection);
  });

  test("a boolean shorthand needs no text and an unrecorded text is marked, not invented", () => {
    const projection = projectJsxProps([site(1, [prop("disabled", "boolean-shorthand"), prop("data", "expression")])]);
    assert.strictEqual(projection.props.find((p) => p.name === "disabled")?.values[0]?.display, "true");
    assert.strictEqual(projection.props.find((p) => p.name === "data")?.values[0]?.display, "(value text not recorded)");
  });

  test("prop names that look like object internals are handled as data", () => {
    const projection = projectJsxProps([site(1, [prop("__proto__", "string", '"x"'), prop("constructor", "number", "1"), prop("toString", "identifier", "t")])]);
    assert.deepStrictEqual(projection.props.map((p) => p.name), ["__proto__", "constructor", "toString"]);
    assert.strictEqual(({} as Record<string, unknown>).polluted, undefined);
  });
});
