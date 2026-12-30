// AH-17: renderer switch at run time (the setting cogic.experimental.renderer is changed in the user settings file while the host runs; no input device).
// Checks that the props label state of one renderer never shows in the other: WebGL zoomed in (labels) -> React Flow -> Fit (none) -> WebGL (none) -> zoom in (labels) -> React Flow.
// Usage: node switch_check.mjs <extensionPath> <workspace> <outDir>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outDir] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, renderer: "webgl" });
const settingsFile = path.join(s.OUT, "user-data", "User", "settings.json");
const log = { steps: [] };
const check = (id, pass, detail) => { log.steps.push({ id, pass: Boolean(pass), detail }); console.log((pass ? "PASS " : "FAIL ") + id + (pass ? "" : "  " + JSON.stringify(detail).slice(0, 300))); };
const setRenderer = (r) => { const st = JSON.parse(fs.readFileSync(settingsFile, "utf8")); st["cogic.experimental.renderer"] = r; fs.writeFileSync(settingsFile, JSON.stringify(st)); };
const glCount = () => s.frame.evaluate(() => (window.__cogicWebglDebug ? window.__cogicWebglDebug.labels().filter((l) => Array.isArray(l.propsLines)).length : -1)).catch(() => -1);
const rfCount = () => s.frame.locator('[data-testid="jsx-props-label"]').count();
const rfZoom = () => s.frame.evaluate(() => { const v = document.querySelector(".react-flow__viewport"); if (!v) return null; const m = /matrix\(([^)]+)\)/.exec(getComputedStyle(v).transform); return m ? Number(m[1].split(",")[0]) : null; });
const waitFor = async (fn, ms = 40000) => { const t0 = Date.now(); while (Date.now() - t0 < ms) { try { if (await fn()) return true; } catch { /* retry */ } await s.sleep(500); } return false; };
const zoomRF = async (steps) => { const box = await s.frame.locator(".canvasFlow .react-flow__pane").first().boundingBox(); for (let i = 0; i < steps; i++) { await s.page.mouse.move(box.x + box.width * 0.42, box.y + box.height * 0.4); await s.page.mouse.wheel(0, -40); await s.sleep(1100); } };
try {
  for (let i = 0; i < 22; i++) await s.wheel(-40);
  check("S1 WebGL zoomed in: 5 props labels, no React Flow labels", (await glCount()) === 5 && (await rfCount()) === 0, { gl: await glCount(), rf: await rfCount() });
  setRenderer("reactflow");
  check("S2 switch to React Flow takes effect", await waitFor(async () => (await s.frame.locator(".canvasFlow .react-flow__pane").count()) > 0 && (await s.frame.locator('[data-renderer="webgl"] canvas').count()) === 0), null);
  await s.sleep(4000);
  const z = await rfZoom(), n1 = await rfCount();
  log.afterSwitch = { zoom: z, labels: n1 };
  // the camera is kept across the switch: at a readable zoom the labels must be there (the state belongs to the new canvas, computed for its own zoom)
  check("S3 after the switch the labels follow the zoom of the new canvas (zoom >= 1.15 -> 5, otherwise 0)", z !== null && (z >= 1.1516 ? n1 === 5 : n1 === 0), { z, n1 });
  await s.frame.locator('button[title="Fit Graph"]').click({ delay: 60 }); await s.sleep(2500);
  check("S4 React Flow at Fit: no labels", (await rfCount()) === 0 && (await rfZoom()) < 1.15, { n: await rfCount(), z: await rfZoom() });
  setRenderer("webgl");
  check("S5 switch back to WebGL takes effect, no React Flow label left in the DOM", await waitFor(async () => (await s.frame.locator('[data-renderer="webgl"] canvas').count()) > 0 && (await rfCount()) === 0), null);
  await s.sleep(5000);
  check("S6 WebGL at Fit: no labels", (await glCount()) === 0, await glCount());
  for (let i = 0; i < 22; i++) { await s.frame.locator('[data-renderer="webgl"] canvas').first().hover().catch(() => {}); const box = await s.frame.locator('[data-renderer="webgl"] canvas').first().boundingBox(); await s.page.mouse.move(box.x + box.width * 0.42, box.y + box.height * 0.4); await s.page.mouse.wheel(0, -40); await s.sleep(1100); }
  check("S7 WebGL zoomed in again: 5 labels", (await glCount()) === 5, await glCount());
  setRenderer("reactflow");
  await waitFor(async () => (await s.frame.locator(".canvasFlow .react-flow__pane").count()) > 0, 40000); await s.sleep(4000);
  const z2 = await rfZoom(), n2 = await rfCount();
  check("S8 second switch to React Flow: labels follow the zoom again", z2 !== null && (z2 >= 1.1516 ? n2 === 5 : n2 === 0), { z2, n2 });
  await s.shot("after-second-switch");
} catch (e) { check("RUN no exception", false, String(e?.message ?? e)); }
finally { fs.writeFileSync(path.join(s.OUT, "switch-report.json"), JSON.stringify(log, null, 1)); await s.close(); }
console.log(`${log.steps.filter((c) => c.pass).length}/${log.steps.length} checks passed`);
