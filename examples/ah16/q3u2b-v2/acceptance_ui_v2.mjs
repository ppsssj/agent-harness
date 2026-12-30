// UI acceptance v2 for Q3 U2b with the owner's AH-16 label design (the AH-14 version 1 stays frozen and unchanged next to it).
// Runs the real extension in a real VS Code host through the Playwright harness. Reads the read-only diagnostic window.__cogicWebglDebug.labels(), whose entries must carry
// `propsLines` (string[] | null) for a props label. No real mouse or keyboard is used.
// Usage: node acceptance_ui.mjs <extensionPath> <fixtureWorkspace> <outDir>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outArg] = process.argv.slice(2);
const OUT = path.resolve(outArg);
fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(OUT, { recursive: true });
const checks = [];
const check = (id, pass, detail) => { checks.push({ id, pass: Boolean(pass), detail }); console.log((pass ? "PASS " : "FAIL ") + id + (pass ? "" : "  " + String(JSON.stringify(detail)).slice(0, 300))); };

const EXPECT = {
  "App.tsx->Card.tsx": ["count: 2 values", "onSelect={handleSelect}", "title: 2 values", "2 sites · +2 more props"],
  "Toolbar.tsx->Button.tsx": ["label: 2 values", "onClick={onSave}", "2 sites · + spread"],
  "App.tsx->Badge.tsx": ['label="live"'],
  "Toolbar.tsx->Badge.tsx": ['label="beta"'],
  "App.tsx->Toolbar.tsx": ["extra={extra}", "onSave={save}"],
};
const edgeKey = (id) => {
  const m = /([A-Za-z]+\.tsx):\d+->(?:[a-z]+:)?[^@]*?([A-Za-z]+\.tsx):\d+@@jsx@@/.exec(String(id));
  return m ? `${m[1]}->${m[2]}` : null;
};
const propsOf = (labels) => labels.filter((l) => Array.isArray(l.propsLines));

async function sweepIn(s, steps) {
  const rows = [];
  for (let i = 0; i <= steps; i++) {
    if (i > 0) await s.wheel(-40);
    const st = await s.state();
    rows.push({ i, ...st, props: propsOf(await s.labels()).length });
  }
  return rows;
}

let s;
try {
  // ---- Adaptive + D2 (the owner's verified configuration)
  s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(OUT, "adaptive-d2"), policy: "adaptive", params: { fixedGeometry: "d2" } });
  const at0 = await s.state();
  check("A1 zoomed out (Fit) at the Symbol layer: no props label", at0.lod === "symbol" && propsOf(await s.labels()).length === 0, at0);
  const sweep = await sweepIn(s, 28);
  fs.writeFileSync(path.join(OUT, "sweep.json"), JSON.stringify(sweep, null, 1));
  const first = sweep.find((r) => r.props > 0);
  check("B1 zooming in makes the five JSX relation labels appear", Boolean(first) && sweep[sweep.length - 1].props === 5, { first, last: sweep[sweep.length - 1] });
  check("B2 first appearance is at a readable zoom (0.6 to 2.2) and the layer is Symbol", Boolean(first) && first.zoom >= 0.6 && first.zoom <= 2.2 && first.lod === "symbol", first);
  const monotone = first ? sweep.filter((r) => r.i >= first.i).every((r) => r.props === 5) : false;
  check("B3 once visible they stay visible while zooming in", monotone, sweep.map((r) => r.props));
  const all = await s.labels();
  const withProps = propsOf(all);
  await s.shot("zoomed-in");
  for (const [key, lines] of Object.entries(EXPECT)) {
    const hit = withProps.filter((l) => edgeKey(l.edgeId) === key);
    check("C " + key + " exact lines", hit.length === 1 && JSON.stringify(hit[0].propsLines) === JSON.stringify(lines), { got: hit.map((h) => h.propsLines), want: lines });
  }
  check("C6 only JSX relation labels carry props lines", all.filter((l) => l.propsLines != null && !/@@jsx@@$/.test(String(l.edgeId))).length === 0, null);
  check("C7 props labels are not hidden by the existing declutter rules", withProps.every((l) => !l.covered && !l.zoomHidden), withProps.map((l) => ({ id: edgeKey(l.edgeId), covered: l.covered, zoomHidden: l.zoomHidden })));
  const isFooter = (t) => /^\d+ sites|^\+\d+ more props?|^\+ spread/.test(t);
  check("C8 at most three prop rows per label, each at most 24 characters", withProps.every((l) => l.propsLines.filter((t) => !isFooter(t)).length <= 3 && l.propsLines.filter((t) => !isFooter(t)).every((t) => [...t].length <= 24)), withProps.map((l) => l.propsLines));
  check("C9 a single use site is never announced", withProps.every((l) => !l.propsLines.some((t) => /^1 sites?$/.test(t))), withProps.map((l) => l.propsLines));
  check("C10 no old '(+N value)' marker and different values are never shown as one value", withProps.every((l) => !l.propsLines.some((t) => /\(\+\d+ values?\)/.test(t))), withProps.map((l) => l.propsLines));
  // zooming back out hides them again
  for (let i = 0; i < 28; i++) await s.wheel(40);
  const back = await s.state();
  check("E1 zooming out again hides them", propsOf(await s.labels()).length === 0 && back.zoom < (first?.zoom ?? 0), back);
  // ---- layers: Folder and File never show props, however far in
  for (const layer of ["Folder", "File"]) {
    await s.setView(layer);
    await s.fit();
    const rows = await sweepIn(s, 24);
    check(`F ${layer} layer: no props label at any zoom`, rows.every((r) => r.props === 0 && r.lod === layer.toLowerCase()), rows.filter((r) => r.props > 0 || r.lod !== layer.toLowerCase()).slice(0, 3));
  }
  // ---- Alt zoom at the pinned File layer: zoom changes, the layer does not, still no props label
  await s.fit();
  const z0 = await s.state();
  for (let i = 0; i < 12; i++) await s.wheel(-40, { alt: true });
  const z1 = await s.state();
  check("G Alt + wheel at a pinned File layer zooms without changing the layer and shows no props label", z1.zoom > z0.zoom && z1.lod === "file" && propsOf(await s.labels()).length === 0, { z0, z1 });
  await s.setView("Auto");
  await s.close(); s = null;
  // ---- fixed policy: unchanged product, no props label
  s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(OUT, "fixed"), policy: "fixed", params: null });
  const fx = await sweepIn(s, 28);
  check("H policy fixed: no props label at any zoom (product default unchanged)", fx.every((r) => r.props === 0), fx.filter((r) => r.props > 0).slice(0, 3));
} catch (e) {
  check("RUN no exception", false, String(e?.message ?? e));
} finally {
  await s?.close();
  const pass = checks.length > 0 && checks.every((c) => c.pass);
  fs.writeFileSync(path.join(OUT, "report.json"), JSON.stringify({ extensionPath, pass, passed: checks.filter((c) => c.pass).length, total: checks.length, checks }, null, 1));
  console.log(`${checks.filter((c) => c.pass).length}/${checks.length} checks passed`);
  process.exitCode = pass ? 0 : 1;
}
