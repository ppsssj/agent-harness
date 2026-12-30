// AH-16 (v2 of the AH-15 script, Toolbar relations added) real-screen evidence, the same script for Before and After: zoom sequence, label close-ups, Alt zoom, Ctrl zoom, pinned layers, Focus Detail, Inspector relation data.
// Playwright harness (the owner's launch and settings, Adaptive + D2 + WebGL); no real mouse or keyboard of the PC. One host at a time.
// Usage: node ui_states.mjs <extensionPath> <fixtureWorkspace> <outDir>
// Card/App positions are the drawn positions at Fit of the fixture (identical on every run: the layout is deterministic, see the fingerprint comparison).
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outDir] = process.argv.slice(2);
const CARD_AT = (process.env.CARD_AT ?? "590,820").split(",").map(Number);
const APP_AT = (process.env.APP_AT ?? "585,324").split(",").map(Number);
const TOOLBAR_AT = (process.env.TOOLBAR_AT ?? "851,819").split(",").map(Number);
const only = (process.env.ONLY ?? "").split(",").filter(Boolean);
const on = (k) => !only.length || only.includes(k);
const s = await openCogic({ extensionPath, workspaceSrc, outDir });
const log = { extensionPath, steps: [] };
const propsOnly = async () => (await s.labels()).filter((l) => Array.isArray(l.propsLines)).map((l) => ({ edgeId: l.edgeId, propsLines: l.propsLines, x: l.x, y: l.y, w: l.w, h: l.h }));
async function record(name, extra = {}) {
  const st = await s.state();
  const props = await propsOnly();
  log.steps.push({ name, ...st, propsLabels: props.length, ...extra });
  await s.shot(name);
  return { st, props };
}
const modifier = async (key, steps) => {
  for (let i = 0; i < steps; i++) {
    const box = await s.canvas.boundingBox();
    await s.page.mouse.move(box.x + box.width * 0.42, box.y + box.height * 0.4);
    await s.page.keyboard.down(key); await s.page.mouse.wheel(0, -40); await s.page.keyboard.up(key); await s.sleep(1100);
  }
};
const world2page = (label, vp, box) => ({ x: box.x + label.x * vp.zoom + vp.x, y: box.y + label.y * vp.zoom + vp.y });
try {
  if (on("main")) {
  // 1. zoom sequence (labels hidden when out, drawn when in)
  for (let i = 0; i <= 28; i++) {
    if (i > 0) await s.wheel(-40);
    if (i % 2 === 0) await record(`seq-${String(i).padStart(2, "0")}`);
  }
  // 2. close-ups: zoom toward each relation's label point (Before has no label there; the same view is taken)
  await s.fit();
  const vp0 = await s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
  const routes = await s.frame.evaluate(() => window.__cogicWebglDebug.routes().filter((r) => /@@jsx@@$/.test(String(r.id))).map((r) => ({ id: r.id, labelX: r.labelX, labelY: r.labelY })));
  const box = await s.canvas.boundingBox();
  log.routes = routes;
  for (const key of ["Card.tsx", "Button.tsx", "Badge.tsx"]) {
    await s.fit();
    const vp = await s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
    const r = routes.find((q) => String(q.id).includes(key) && q.labelX != null);
    if (!r) continue;
    const at = world2page({ x: r.labelX, y: r.labelY }, vp, box);
    await s.page.mouse.move(at.x, at.y);
    for (let i = 0; i < 16; i++) { await s.page.mouse.wheel(0, -40); await s.sleep(900); }
    await record(`closeup-${key.replace(".tsx", "").toLowerCase()}`, { anchor: at });
  }
  // keep the state with labels for the Inspector comparison below
  await s.fit();
  for (let i = 0; i < 20; i++) await s.wheel(-40);
  const labelsAtZoom = await propsOnly();
  log.labelsAtZoom = labelsAtZoom;
  // 3. Alt zoom and Ctrl zoom from Fit (Auto)
  await s.fit(); await modifier("Alt", 14); await record("alt-zoom");
  await s.fit(); await modifier("Control", 14); await record("ctrl-zoom");
  // 4. pinned layers, zoomed in the same amount
  for (const layer of ["Folder", "File", "Symbol"]) {
    await s.setView(layer); await s.fit();
    for (let i = 0; i < 14; i++) await s.wheel(-40);
    await record(`pinned-${layer.toLowerCase()}-zoomed`);
  }
  await s.setView("Auto"); await s.fit();
  }
  if (on("inspector")) {
  // 5. Inspector: select App, open Relations, read the JSX props lists of its relations (DOM)
  await s.page.mouse.click(APP_AT[0], APP_AT[1], { delay: 80 }); await s.sleep(2500);
  const relTab = s.frame.getByText(/^Relations\s*\d+/).first();
  if (await relTab.count()) { await relTab.click({ delay: 60 }); await s.sleep(1500); }
  log.inspectorText = (await s.frame.locator(".inspector, aside, [class*=nspector]").first().innerText().catch(() => "")).slice(0, 3000);
  const inspector = await s.frame.evaluate(() => [...document.querySelectorAll('[data-testid="jsx-props"]')].map((el) => ({
    edgeId: el.closest("[data-edge-id]")?.getAttribute("data-edge-id") ?? null,
    sites: [...el.querySelectorAll(".jsxPropsSite")].map((site) => [...site.querySelectorAll(".jsxProp")].map((p) => p.textContent?.replace(/\s+/g, " ").trim())),
  })));
  log.inspector = inspector;
  await record("inspector-app-relations", { inspectorBlocks: inspector.length });
  // the two relations of Toolbar (Button, Badge): a new view first, then select Toolbar and read its relations
  await s.setView("Auto"); await s.fit();
  await s.page.mouse.click(TOOLBAR_AT[0], TOOLBAR_AT[1], { delay: 80 }); await s.sleep(2500);
  const relTab2 = s.frame.getByText(/^Relations\s*\d+/).first();
  if (await relTab2.count()) { await relTab2.click({ delay: 60 }); await s.sleep(1500); }
  log.inspectorToolbar = await s.frame.evaluate(() => [...document.querySelectorAll('[data-testid="jsx-props"]')].map((el) => ({
    edgeId: el.closest("[data-edge-id]")?.getAttribute("data-edge-id") ?? null,
    sites: [...el.querySelectorAll(".jsxPropsSite")].map((site) => [...site.querySelectorAll(".jsxProp")].map((p) => p.textContent?.replace(/\s+/g, " ").trim())),
  })));
  await record("inspector-toolbar-relations", { inspectorBlocks: log.inspectorToolbar.length });
  }
  if (on("focus")) {
  // 6. Focus Detail on the Card card (a new view first)
  await s.setView("Auto"); await s.fit();
  await s.page.mouse.click(CARD_AT[0], CARD_AT[1], { delay: 80 }); await s.sleep(3000);
  await record("focus-detail-card");
  }
} catch (e) {
  log.error = String(e?.message ?? e);
  console.error("ERROR", log.error);
} finally {
  fs.writeFileSync(path.join(s.OUT, "log.json"), JSON.stringify(log, null, 1));
  await s.close();
}
console.log("steps", log.steps.length, log.error ? "ERROR " + log.error.slice(0, 120) : "ok");
