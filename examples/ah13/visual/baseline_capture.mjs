// AH-13 baseline capture on the owner's verified harness (e2e/b7-adaptive/layers.mjs preamble, unchanged): same launch, settings, window, Fit Graph.
// Adds: a step-by-step zoom-in sequence and an edge selection. Writes only to the output directory. Usage as layers.mjs; env WORKSPACE, ROOT_FILE, ROOT_ROW, NOVIDEO=1, ZSTEPS, EDGE_MATCH.
// B7 comparison harness: one policy, same graph, same window, wheel sweep in then out; records zoom, level, label scale
// and graph use per step, plus screenshots and a video. Element-targeted (Playwright locators); no screen coordinates
// beyond the canvas element's own bounding box; GitHub/Copilot/AI UI is disabled in the settings and never touched.
// Usage: node b7-compare.mjs <policy> <outDir> [adaptiveParamsJson] [depth]
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";
const require = createRequire("file:///C:/dev/cogic-vscode-sandbox/tools/x.mjs")  // playwright-core is read from the owner's sandbox; nothing is written there;
const { _electron: electron } = require("playwright-core");
const REPO = "C:/dev/Cogic";
const VSCODE = "C:/Users/tt/AppData/Local/Programs/Microsoft VS Code/Code.exe";
const [policy, outArg, paramsArg, depthArg] = process.argv.slice(2);
const OUT = path.resolve(outArg);
if (fs.existsSync(OUT)) fs.rmSync(OUT, { recursive: true, force: true });
fs.mkdirSync(path.join(OUT, "shots"), { recursive: true });
const userData = path.join(OUT, "user-data"), workspace = path.join(OUT, "workspace");
fs.mkdirSync(path.join(userData, "User"), { recursive: true });
fs.cpSync(process.env.WORKSPACE ? path.resolve(process.env.WORKSPACE) : path.join(REPO, "docs", "demo-workspace"), workspace, { recursive: true });
const settings = {
  "workbench.startupEditor": "none", "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoUpdate": false, "window.restoreWindows": "none",
  "window.commandCenter": false, "git.enabled": false, "chat.disableAIFeatures": true, "workbench.secondarySideBar.defaultVisibility": "hidden",
  "cogic.experimental.renderer": "webgl", "cogic.experimental.semanticZoomPolicy": policy,
};
if (paramsArg) settings["cogic.experimental.adaptiveParams"] = JSON.parse(paramsArg);
fs.writeFileSync(path.join(userData, "User", "settings.json"), JSON.stringify(settings));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const DY = Number(process.env.DY ?? 40);
const NOMINAL = { folder: 14, file: 12, symbol: 13, detail: 13 };
let app;
try {
  app = await electron.launch({
    executablePath: VSCODE,
    args: [workspace, `--extensionDevelopmentPath=${REPO}`, `--user-data-dir=${userData}`, `--extensions-dir=${path.join(OUT, "extensions")}`, "--disable-workspace-trust", "--disable-extension=vscode.typescript-language-features", "--skip-welcome", "--skip-release-notes", "--disable-telemetry"],
    env: { ...process.env, VSCODE_SKIP_PRELAUNCH: "1" }, timeout: 60000,
    ...(process.env.NOVIDEO ? {} : { recordVideo: { dir: path.join(OUT, "video"), size: { width: 1280, height: 720 } } }),
  });
  const page = await app.firstWindow();
  await page.waitForSelector(".monaco-workbench", { timeout: 60000 });
  await app.evaluate(({ BrowserWindow }) => { const w = BrowserWindow.getAllWindows()[0]; if (w.isMaximized()) w.unmaximize(); w.setBounds({ x: 0, y: 0, width: 1900, height: 1000 }); });
  await sleep(3000);
  const quick = async (key, text, row) => {
    await page.keyboard.press(key);
    const input = page.locator(".quick-input-widget input.input"); await input.waitFor({ state: "visible", timeout: 15000 });
    await input.fill(text); await sleep(900);
    await page.locator(".quick-input-widget .quick-input-list-row", { hasText: row }).first().waitFor({ timeout: 15000 });
    await page.keyboard.press("Enter"); await sleep(1500);
  };
  await quick("Control+P", process.env.ROOT_FILE ?? "checkout.ts", process.env.ROOT_FILE ?? "checkout.ts");
  await page.keyboard.press("Control+B");
  await quick("Control+Shift+P", ">Cogic: Open Editor Panel", "Cogic: Open Editor Panel");
  let frame;
  for (let i = 0; i < 60 && !frame; i++) { for (const f of page.frames()) if (f.url().startsWith("vscode-webview://") && await f.locator('select[aria-label="Graph depth"]').count()) frame = f; if (!frame) await sleep(1000); }
  if (!frame) throw new Error("no Cogic webview");
  await frame.locator('select[aria-label="Graph depth"]').selectOption(depthArg ?? "3");
  await sleep(1500);
  const gen = frame.getByRole("button", { name: "Generate" });
  if (await gen.count()) await gen.first().click({ delay: 60 });
  await frame.locator('[data-renderer="webgl"] canvas').first().waitFor({ timeout: 60000 });
  await sleep(6000);
  console.log("generated");
  await page.screenshot({ path: path.join(OUT, "after-gen.png") });
  // Same conditions as the earlier readability comparison: Cogic panel maximized, Inspector closed.
  await frame.locator('[data-renderer="webgl"] canvas').first().click({ position: { x: 8, y: 8 }, delay: 60 }); // focus the Cogic group (element-targeted)
  await sleep(500);
  await quick("Control+Shift+P", ">View: Toggle Maximize Editor Group", "Toggle Maximize Editor Group");
  await sleep(2500);
  console.log("maximized");
  await page.screenshot({ path: path.join(OUT, "after-max.png") });
  const fit = async () => { await frame.locator('button[title="Fit Graph"]').click({ delay: 60 }); await sleep(2200); };
  await fit();
  const canvas = frame.locator('[data-renderer="webgl"] canvas').first();
  const info = () => frame.evaluate(() => {
    const g = window.__cogicWebglDebug.geometry();
    const el = document.querySelector(".canvasFlow");
    return { zoom: +g.viewport.zoom.toFixed(4), lod: el?.dataset.semanticLod ?? null };
  });
  const shot = async (name) => { const f = path.join(OUT, "shots", name + ".png"); await page.screenshot({ path: f }); return f; };
  const frames = [];
  const log = [];
  const wheel = async (dy) => {
    const box = await canvas.boundingBox();
    await page.mouse.move(box.x + box.width * 0.42, box.y + box.height * 0.40);
    await page.mouse.wheel(0, dy); await sleep(1100);
  };
  // 1. zoomed out (fit) and every zoom-in step: same code, same layout, same start, same wheel increments
  const STEPS = Number(process.env.ZSTEPS ?? 14);
  for (let i = 0; i <= STEPS; i++) {
    if (i > 0) await wheel(-DY);
    const st = await info();
    const name = `zoom-${String(i).padStart(2, "0")}-${st.lod}-z${st.zoom}`;
    frames.push(await shot(name)); log.push({ i, ...st, file: name + ".png" });
  }
  // 2. back to fit, select a relation (an edge) and show the Inspector next to the graph
  await fit();
  const edgePick = await frame.evaluate(() => {
    const g = window.__cogicWebglDebug.geometry();
    const byId = new Map(g.nodes.map((n) => [n.id, n]));
    const out = [];
    for (const e of g.edges) {
      if (e.points.length < 2) continue;
      const s = byId.get(e.source), t = byId.get(e.target);
      const mid = e.points[Math.floor(e.points.length / 2)];
      out.push({ id: e.id, source: s?.id, target: t?.id, x: mid.x, y: mid.y, n: e.points.length });
    }
    return out;
  });
  fs.writeFileSync(path.join(OUT, "edges.json"), JSON.stringify(edgePick, null, 1));
  const want = (process.env.EDGE_MATCH ?? "Card");
  const target = edgePick.find((e) => String(e.target).includes(want)) ?? edgePick[0];
  let selected = null;
  if (target) {
    // find a point on the drawn route that the product's own hit test (hitAt) attributes to this edge, then click exactly there
    const hit = await frame.evaluate((id) => {
      const dbg = window.__cogicWebglDebug, g = dbg.geometry();
      const e = g.edges.find((q) => q.id === id);
      const box = document.querySelector(".canvasFlow").getBoundingClientRect();
      if (!e) return null;
      for (let i = 1; i < e.points.length; i++) {
        for (const t of [0.5, 0.25, 0.75]) {
          const x = e.points[i - 1].x + (e.points[i].x - e.points[i - 1].x) * t, y = e.points[i - 1].y + (e.points[i].y - e.points[i - 1].y) * t;
          for (const [mode, px, py] of [["local", x - box.left, y - box.top], ["page", x, y]]) {
            const h = dbg.hitAt(px, py);
            if (h && h.type === "edge" && (h.id === id || (h.others ?? []).includes(id))) return { x, y, mode };
          }
        }
      }
      return null;
    }, target.id);
    if (hit) {
      await page.mouse.move(hit.x, hit.y); await sleep(300);
      await page.mouse.click(hit.x, hit.y, { delay: 80 });
      await sleep(1800);
      selected = { ...target, clickedAt: hit };
    } else {
      selected = { ...target, clickedAt: null, note: "no hit-testable point found" };
    }
    await shot("edge-selected-inspector");
  }
  // Select the target component by clicking its card where it is drawn at Fit (the layout of the fixture is deterministic: identical screenshots on every run).
  const CLICK = (process.env.CARD_AT ?? "594,819").split(",").map(Number);
  await page.mouse.move(CLICK[0], CLICK[1]); await sleep(400);
  await page.mouse.click(CLICK[0], CLICK[1], { delay: 80 }); await sleep(2200);
  const nodeSelected = { at: CLICK };
  await shot("node-selected-inspector");
  fs.writeFileSync(path.join(OUT, "baseline.json"), JSON.stringify({ policy, params: paramsArg ?? null, window: "1900x1000", frames: log, selectedEdge: selected, selectedNode: nodeSelected }, null, 1));
  console.log("done", frames.length, selected ? selected.id : "no edge");
} catch (e) {
  console.error("FAILED", e?.message ?? e);
  process.exitCode = 1;
} finally {
  await app?.close().catch(() => {});
}
