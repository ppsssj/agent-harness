// AH-17: the same sequence on either renderer and either build. Records, per step, the zoom, the layer and the props labels (their lines), so that
//   After against Before shows no change of any zoom or layer (regression), and React Flow against WebGL shows the same labels at the same zoom.
// Playwright harness, no real input devices. Usage: node rf_checks.mjs <extensionPath> <workspace> <outDir> <webgl|reactflow> [rootFile] [depth]
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outDir, renderer = "webgl", rootFile = "App.tsx", depth = "2"] = process.argv.slice(2);
const report = { extensionPath, renderer, parts: {} };
const props = async (s) => (await s.labels()).filter((l) => Array.isArray(l.propsLines));
const norm = (lines) => lines.map((l) => [...l.propsLines].join("|")).sort();
const stepRow = async (s, i, extra = {}) => { const st = await s.state(); const p = await props(s); return { i, zoom: st.zoom, lod: st.lod, props: p.length, lines: norm(p), ...extra }; };
const modifier = async (s, key, steps, rows) => {
  for (let i = 0; i < steps; i++) {
    const box = await s.canvas.boundingBox();
    await s.page.mouse.move(box.x + box.width * 0.42, box.y + box.height * 0.4);
    await s.page.keyboard.down(key); await s.page.mouse.wheel(0, -40); await s.page.keyboard.up(key); await s.sleep(1100);
    if (i % 2 === 1) rows.push(await stepRow(s, i + 1));
  }
};
const PARTS = (process.env.PARTS ?? "").split(",").filter(Boolean);
const STEPS = Number(process.env.MOD_STEPS ?? 14);
const part = async (name, fn) => { if (PARTS.length && !PARTS.includes(name)) return; try { report.parts[name] = await fn(); } catch (e) { report.parts[name] = { error: String(e?.message ?? e) }; console.error("ERROR in", name, String(e?.message ?? e).slice(0, 200)); } };

let s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(outDir, "main"), renderer, rootFile, depth });
try {
  await part("zoomSweep", async () => { const rows = [await stepRow(s, 0)]; for (let i = 1; i <= 28; i++) { await s.wheel(-40); rows.push(await stepRow(s, i)); } await s.shot("zoomed-in"); return rows; });
  await part("zoomBackOut", async () => { for (let i = 0; i < 28; i++) await s.wheel(40); return await stepRow(s, 28); });
  await part("altZoom", async () => { await s.fit(); const rows = [await stepRow(s, 0)]; await modifier(s, "Alt", STEPS, rows); await s.shot("alt-zoom"); return rows; });
  await part("ctrlZoom", async () => { await s.fit(); const rows = [await stepRow(s, 0)]; await modifier(s, "Control", STEPS, rows); await s.shot("ctrl-zoom"); return rows; });
  await part("pinnedLayers", async () => {
    const out = {};
    for (const layer of ["Folder", "File", "Symbol"]) {
      const btn = s.frame.locator(`.viewOptions [data-view="${layer.toLowerCase()}"]`);
      const disabled = (await btn.count()) === 0 ? "missing" : await btn.first().isDisabled();
      if (disabled === true || disabled === "missing") { out[layer] = { disabled }; continue; }
      await s.setView(layer); await s.fit();
      const rows = [await stepRow(s, 0)]; for (let i = 1; i <= STEPS; i++) { await s.wheel(-40); if (i % 5 === 0) rows.push(await stepRow(s, i)); }
      out[layer] = { disabled, rows }; await s.shot("pinned-" + layer.toLowerCase());
    }
    try { await s.setView("Auto"); } catch { /* not available */ }
    return out;
  });
  await part("focusCard", async () => {
    try { await s.setView("Auto"); } catch { /* not available */ }
    await s.fit();
    if (s.rf) { const ok = await s.frame.evaluate(() => { const n = [...document.querySelectorAll(".react-flow__node-code")].find((x) => /Card\.tsx:0$/.test(x.getAttribute("data-id") ?? "")); if (!n) return false; n.dispatchEvent(new MouseEvent("click", { bubbles: true })); return true; }); if (!ok) throw new Error("Card node not found"); }
    else await s.page.mouse.click(590, 820, { delay: 80 });
    await s.sleep(3000); await s.shot("focus-card");
    return await stepRow(s, 0);
  });
} finally { await s.close(); }
// policy fixed: product default unchanged, no props label at any zoom
if (!PARTS.length || PARTS.includes("policyFixed")) s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(outDir, "fixed"), renderer, rootFile, depth, policy: "fixed", params: null });
if (!PARTS.length || PARTS.includes("policyFixed")) try {
  await part("policyFixed", async () => { const rows = [await stepRow(s, 0)]; for (let i = 1; i <= 28; i++) { await s.wheel(-40); if (i % 4 === 0) rows.push(await stepRow(s, i)); } return rows; });
} finally { await s.close(); }
fs.mkdirSync(outDir, { recursive: true });
fs.writeFileSync(path.join(outDir, "rf-checks.json"), JSON.stringify(report, null, 1));
console.log(renderer, Object.entries(report.parts).map(([k, v]) => k + (v.error ? ":ERROR" : ":ok")).join(" "));
