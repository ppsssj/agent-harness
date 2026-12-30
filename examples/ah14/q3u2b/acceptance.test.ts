// Hidden acceptance test for AH-14 Q3 unit 2b, part 1: the pure label model and the visibility rule. NOT shown to any agent.
// Copied into the finished clone as src/test/zzAcceptanceQ3U2b.test.ts, compiled outside the clone and run once with mocha (tdd), then removed.
// Every text and number here is PROVISIONAL (owner review of the real screen pending).
import * as assert from "assert";
import { nominalFontPx, propsEdgeLabelFrom, propsLabelVisible } from "../shared/jsxPropsEdgeLabel";
import type { JsxProp, JsxSite } from "../shared/protocol";

function prop(name: string, valueKind: JsxProp["valueKind"], valueText?: string, delivered: JsxProp["delivered"] = "yes"): JsxProp {
  return { name, valueKind, ...(valueText !== undefined ? { valueText } : {}), delivered, receivedAs: null };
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
const texts = (label: ReturnType<typeof propsEdgeLabelFrom>) => (label ? label.lines.map((l) => l.text) : null);
const kinds = (label: ReturnType<typeof propsEdgeLabelFrom>) => (label ? label.lines.map((l) => l.kind) : null);

suite("Q3 U2b: props edge label model", () => {
  test("nothing to draw gives null: no sites, an empty list, sites without props or spreads", () => {
    assert.strictEqual(propsEdgeLabelFrom(null), null);
    assert.strictEqual(propsEdgeLabelFrom(undefined), null);
    assert.strictEqual(propsEdgeLabelFrom([]), null);
    assert.strictEqual(propsEdgeLabelFrom([site(1, []), site(2, [])]), null);
    assert.strictEqual(propsEdgeLabelFrom([site(1, [prop("key", "string", '"k"', "no")])]), null);  // only a React key: no prop reaches the component
  });

  test("the real fixture case: two uses of Card with different values and five props", () => {
    const sites = [
      site(18, [prop("title", "string", '"Overview"'), prop("count", "expression", "items.length"), prop("onSelect", "identifier", "handleSelect"), prop("disabled", "boolean-shorthand"), prop("variant", "string", '"primary"')]),
      site(21, [prop("title", "string", '"Details"'), prop("count", "number", "2"), prop("onSelect", "identifier", "handleSelect")]),
    ];
    const label = propsEdgeLabelFrom(sites);
    assert.deepStrictEqual(texts(label), ["2 sites", "count=2 (+1 value)", "onSelect={handleSelect}", 'title="Details" (+1 value)', "+2 more props"]);
    assert.deepStrictEqual(kinds(label), ["sites", "prop", "prop", "prop", "more"]);
    assert.deepStrictEqual({ s: label?.siteCount, h: label?.hiddenProps, o: label?.otherValues }, { s: 2, h: 2, o: 2 });
  });

  test("the fixture case with a spread of unknown content: one site line, rows, the spread line last", () => {
    const sites = [site(5, [prop("label", "string", '"Save"'), prop("onClick", "identifier", "onSave")]), site(6, [prop("label", "string", '"Reset"')], { spreads: [{ expression: "extra", names: null }] })];
    const label = propsEdgeLabelFrom(sites);
    assert.deepStrictEqual(texts(label), ["2 sites", 'label="Reset" (+1 value)', "onClick={onSave}", "+ spread (unknown props)"]);
    assert.deepStrictEqual(kinds(label), ["sites", "prop", "prop", "spread"]);
  });

  test("the site line says 1 site or N sites", () => {
    assert.strictEqual(texts(propsEdgeLabelFrom([site(1, [num("a")])]))?.[0], "1 site");
    assert.strictEqual(texts(propsEdgeLabelFrom([site(1, [num("a")]), site(2, [num("a")]), site(3, [num("a")])]))?.[0], "3 sites");
  });

  test("a prop with other values shows how many: (+1 value), (+2 values); one with a single value shows nothing", () => {
    const sites = [site(1, [prop("v", "string", '"a"'), num("w")]), site(2, [prop("v", "string", '"b"'), num("w")]), site(3, [prop("v", "number", "7"), num("w")])];
    const rows = texts(propsEdgeLabelFrom(sites))?.slice(1);
    assert.deepStrictEqual(rows, ['v="a" (+2 values)', "w=1"]);
    assert.ok(!/value/.test(rows?.[1] ?? ""));
  });

  test("the other-values marker is not cut with the 24 character row", () => {
    const long = "q".repeat(60);
    const label = propsEdgeLabelFrom([site(1, [prop("v", "identifier", long)]), site(2, [prop("v", "identifier", "short")])]);
    const row = label?.lines[1].text ?? "";
    assert.ok(row.endsWith(" (+1 value)"));
    assert.ok(row.startsWith("v={"));
    assert.ok(row.includes("…"));  // the row part was cut, the marker was not
  });

  test("hidden props are counted apart: +1 more prop, +N more props", () => {
    assert.strictEqual(texts(propsEdgeLabelFrom([site(1, [num("a"), num("b"), num("c"), num("d")])]))?.slice(-1)[0], "+1 more prop");
    assert.strictEqual(texts(propsEdgeLabelFrom([site(1, [num("a"), num("b"), num("c"), num("d"), num("e"), num("f")])]))?.slice(-1)[0], "+3 more props");
    assert.ok(!texts(propsEdgeLabelFrom([site(1, [num("a"), num("b"), num("c")])]))?.some((t) => t.includes("more")));
  });

  test("sites, hidden props and other values are three different numbers", () => {
    const sites = [
      site(1, [prop("a", "string", '"1"'), prop("b", "string", '"1"'), prop("c", "string", '"1"'), num("d"), num("e")]),
      site(2, [prop("a", "string", '"2"'), prop("b", "string", '"2"'), prop("c", "string", '"2"')]),
      site(3, [prop("a", "string", '"3"'), prop("b", "string", '"3"')]),
      site(4, [prop("a", "string", '"4"')]),
    ];
    const label = propsEdgeLabelFrom(sites);
    assert.deepStrictEqual({ s: label?.siteCount, h: label?.hiddenProps, o: label?.otherValues }, { s: 4, h: 2, o: 3 + 2 + 1 });  // a: 3 others, b: 2 others, c: 1 other
  });

  test("a known spread is not a marker and an unknown one is; a spread alone still gives a label", () => {
    assert.ok(!texts(propsEdgeLabelFrom([site(1, [num("a")], { spreads: [{ expression: "{ b: 1 }", names: ["b"] }] })]))?.some((t) => t.includes("spread")));
    assert.deepStrictEqual(texts(propsEdgeLabelFrom([site(1, [], { spreads: [{ expression: "rest", names: null }] })])), ["1 site", "+ spread (unknown props)"]);
  });

  test("children are not drawn as a line", () => {
    assert.deepStrictEqual(kinds(propsEdgeLabelFrom([site(1, [num("a")], { children: { count: 3 } })])), ["sites", "prop"]);
  });

  test("the row limit is passed on: limit 1 and limit 0", () => {
    const sites = [site(1, [num("a"), num("b"), num("c")])];
    assert.deepStrictEqual(texts(propsEdgeLabelFrom(sites, 1)), ["1 site", "a=1", "+2 more props"]);
    assert.deepStrictEqual(texts(propsEdgeLabelFrom(sites, 0)), ["1 site", "+3 more props"]);
  });

  test("different values are never shown as one: every prop with more than one value carries the marker", () => {
    const sites = [site(1, [prop("x", "string", '"a"'), prop("y", "string", '"a"')]), site(2, [prop("x", "string", '"b"'), prop("y", "string", '"a"')])];
    const rows = propsEdgeLabelFrom(sites)?.lines.filter((l) => l.kind === "prop") ?? [];
    assert.deepStrictEqual(rows.map((r) => /\(\+\d+ values?\)$/.test(r.text)), [true, false]);
  });

  test("the input is not changed, the result is plain data and does not depend on the site order", () => {
    const sites = [site(3, [prop("z", "number", "1")], { spreads: [{ expression: "s", names: null }] }), site(1, [prop("a", "string", '"p"')]), { ...site(2, [prop("a", "string", '"q"')]), file: "src/B.tsx" }];
    const frozen = deepFreeze(JSON.parse(JSON.stringify(sites)) as JsxSite[]);
    const forward = propsEdgeLabelFrom(frozen);
    assert.deepStrictEqual(propsEdgeLabelFrom([...frozen].reverse()), forward);
    assert.deepStrictEqual(JSON.parse(JSON.stringify(forward)), forward);
  });

  test("prop names that look like object internals are ordinary data", () => {
    const label = propsEdgeLabelFrom([site(1, [prop("__proto__", "string", '"x"'), prop("constructor", "number", "1")])]);
    assert.deepStrictEqual(texts(label)?.slice(1), ['__proto__="x"', "constructor=1"]);
    assert.strictEqual(({} as Record<string, unknown>).polluted, undefined);
  });
});

suite("Q3 U2b: when the props label may be drawn", () => {
  const ok = { layer: "symbol", policyOn: true, exporting: false, zoom: 1.2, nominalPx: 10, targetPx: 11 };

  test("true only at the Symbol layer, under a readability policy, not exporting, and when the text reaches the target size", () => {
    assert.strictEqual(propsLabelVisible(ok), true);
    assert.strictEqual(propsLabelVisible({ ...ok, layer: "folder" }), false);
    assert.strictEqual(propsLabelVisible({ ...ok, layer: "file" }), false);
    assert.strictEqual(propsLabelVisible({ ...ok, layer: "detail" }), false);
    assert.strictEqual(propsLabelVisible({ ...ok, layer: null }), false);
    assert.strictEqual(propsLabelVisible({ ...ok, policyOn: false }), false);
    assert.strictEqual(propsLabelVisible({ ...ok, exporting: true }), false);
  });

  test("the size rule: nominal px times zoom against the target, equal is enough", () => {
    assert.strictEqual(propsLabelVisible({ ...ok, zoom: 1.1, nominalPx: 10, targetPx: 11 }), true);
    assert.strictEqual(propsLabelVisible({ ...ok, zoom: 1.09, nominalPx: 10, targetPx: 11 }), false);
    assert.strictEqual(propsLabelVisible({ ...ok, zoom: 0.5, nominalPx: 22, targetPx: 11 }), true);
    assert.strictEqual(propsLabelVisible({ ...ok, zoom: 0.47 }), false);  // the zoom of the Fit view of the fixture: hidden
  });

  test("invalid numbers never show the label", () => {
    for (const bad of [0, -1, Number.NaN, Number.POSITIVE_INFINITY]) {
      assert.strictEqual(propsLabelVisible({ ...ok, zoom: bad }), false, "zoom " + bad);
      assert.strictEqual(propsLabelVisible({ ...ok, nominalPx: bad }), false, "nominal " + bad);
      assert.strictEqual(propsLabelVisible({ ...ok, targetPx: bad }), false, "target " + bad);
    }
  });
});

suite("Q3 U2b: the label font size for the readability rule", () => {
  test("the px size is read from a CSS font shorthand", () => {
    assert.strictEqual(nominalFontPx("600 10px Inter"), 10);
    assert.strictEqual(nominalFontPx("italic bold 12.5px/1.2 'Foo Bar', sans-serif"), 12.5);
    assert.strictEqual(nominalFontPx("11px system-ui"), 11);
    assert.strictEqual(nominalFontPx("500 9px/14px ui-monospace"), 9);
  });

  test("no usable size gives the fallback (10 unless given)", () => {
    assert.strictEqual(nominalFontPx("bold Inter"), 10);
    assert.strictEqual(nominalFontPx(""), 10);
    assert.strictEqual(nominalFontPx("1rem Inter"), 10);
    assert.strictEqual(nominalFontPx("0px Inter"), 10);
    assert.strictEqual(nominalFontPx("bold Inter", 12), 12);
    assert.strictEqual(nominalFontPx("10pxx Inter"), 10);  // not a px size
  });
});
