// AH-17 real-screen evidence on either renderer ("webgl" | "reactflow"), the same scenario for Before and After builds (same fixture, settings and camera path):
// zoom sequence, close-ups of the single-site / multi-site / spread labels, Inspector of App and Toolbar, Focus. Playwright harness; no real input devices.
// Usage: node ui_states_rf.mjs <extensionPath> <fixtureWorkspace> <outDir> <webgl|reactflow>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outDir, renderer = "webgl"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, renderer });
const rf = renderer === "reactflow";
const log = { extensionPath, renderer, steps: [] };
const propsOnly = async () => (await s.labels()).filter((l) => Array.isArray(l.propsLines)).map((l) => l.propsLines);
const record = async (name, extra = {}) => { const st = await s.state(); const p = await propsOnly(); log.steps.push({ name, ...st, propsLabels: p.length, ...extra }); await s.shot(name); };
const clickNode = async (re) => {
  if (rf) { const ok = await s.frame.evaluate((src) => { const n = [...document.querySelectorAll(".react-flow__node-code")].find((x) => new RegExp(src).test(x.innerText)); if (!n) return false; n.dispatchEvent(new MouseEvent("click", { bubbles: true })); return true; }, re); if (!ok) throw new Error("node not found " + re); }
};
const edgeAnchor = (key) => rf
  ? s.frame.evaluate((k) => { const e = [...document.querySelectorAll(".react-flow__edge")].find((x) => /@@jsx@@/.test(x.getAttribute("data-testid") ?? "") && (x.getAttribute("data-testid") ?? "").includes(k)); const p = e?.querySelector("path"); if (!p) return null; const r = p.getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; }, key)
  : (async () => { const g = await s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport); const rt = await s.frame.evaluate(() => window.__cogicWebglDebug.routes().filter((r) => /@@jsx@@$/.test(String(r.id))).map((r) => ({ id: r.id, x: r.labelX, y: r.labelY }))); const r = rt.find((q) => String(q.id).includes(key) && q.x != null); const cr = await s.canvas.evaluate((el) => { const b = el.getBoundingClientRect(); return { x: b.left, y: b.top }; }); return r ? { x: cr.x + r.x * g.zoom + g.x, y: cr.y + r.y * g.zoom + g.y } : null; })();
try {
  for (let i = 0; i <= 28; i++) { if (i > 0) await s.wheel(-40); if ([0, 14, 16, 22, 28].includes(i)) await record(`seq-${String(i).padStart(2, "0")}`); }
  const cb = await s.canvas.boundingBox(); const cr = await s.canvas.evaluate((el) => { const b = el.getBoundingClientRect(); return { x: b.left, y: b.top }; });
  for (const key of ["Card.tsx", "Button.tsx", "Badge.tsx"]) {
    await s.fit();
    const a = await edgeAnchor(key);
    if (!a) { log.steps.push({ name: "closeup-" + key, error: "no anchor" }); continue; }
    const px = cb.x + (a.x - cr.x), py = cb.y + (a.y - cr.y);
    await s.page.mouse.move(px, py);
    for (let i = 0; i < 16; i++) { await s.page.mouse.wheel(0, -40); await s.sleep(900); }
    await record(`closeup-${key.replace(".tsx", "").toLowerCase()}`, { anchor: { x: px, y: py } });
  }
  await s.fit(); for (let i = 0; i < 20; i++) await s.wheel(-40);
  log.labelsAtZoom = await propsOnly();
  const relations = async () => { const t = s.frame.getByText(/^Relations\s*\d+/).first(); if (await t.count()) { await t.click({ delay: 60 }); await s.sleep(1500); } return s.frame.evaluate(() => [...document.querySelectorAll('[data-testid="jsx-props"]')].map((el) => [...el.querySelectorAll(".jsxPropsSite")].map((site) => [...site.querySelectorAll(".jsxProp")].map((p) => p.textContent?.replace(/\s+/g, " ").trim())))); };
  await s.fit();
  if (rf) await clickNode("^App\(\)"); else await s.page.mouse.click(585, 324, { delay: 80 });
  await s.sleep(2500); log.inspectorApp = await relations(); await record("inspector-app-relations", { blocks: log.inspectorApp.length });
  await s.fit();
  if (rf) await clickNode("^Toolbar\(\)"); else await s.page.mouse.click(851, 819, { delay: 80 });
  await s.sleep(2500); log.inspectorToolbar = await relations(); await record("inspector-toolbar-relations", { blocks: log.inspectorToolbar.length });
  await s.fit();
  if (rf) await clickNode("Card"); else await s.page.mouse.click(590, 820, { delay: 80 });
  await s.sleep(3000); await record("focus-card");
} catch (e) { log.error = String(e?.message ?? e); console.error("ERROR", log.error); }
finally { fs.writeFileSync(path.join(s.OUT, "log.json"), JSON.stringify(log, null, 1)); await s.close(); }
console.log(renderer, "steps", log.steps.length, log.error ? "ERROR " + log.error.slice(0, 120) : "ok");
