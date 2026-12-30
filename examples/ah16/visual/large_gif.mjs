// A real zoom transition on the real React project: one screenshot per wheel step, camera on the densest JSX cluster (same rule as large_states.mjs). Playwright harness; no real input devices.
// Usage: node large_gif.mjs <extensionPath> <workspace> <outDir> [rootFile] [depth] [zoomFrom] [zoomTo]
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outDir, rootFile = "PortfolioPage.tsx", depth = "2", zFrom = "0.9", zTo = "1.9"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, rootFile, depth });
const frames = [];
try {
  const box = await s.canvas.boundingBox();
  await s.setView("Symbol"); await s.fit();
  const pts = await s.frame.evaluate(() => window.__cogicWebglDebug.routes().filter((r) => /@@jsx@@$/.test(String(r.id)) && r.labelX != null).map((r) => ({ x: r.labelX, y: r.labelY })));
  await s.setView("Auto"); await s.fit();
  let best = null;
  for (const p of pts) { const c = pts.filter((q) => Math.abs(q.x - p.x) < 380 && Math.abs(q.y - p.y) < 230).length; if (!best || c > best.c) best = { ...p, c }; }
  const near = pts.filter((q) => Math.abs(q.x - best.x) < 380 && Math.abs(q.y - best.y) < 230);
  const tgt = { x: near.reduce((a, q) => a + q.x, 0) / near.length, y: near.reduce((a, q) => a + q.y, 0) / near.length };
  const vp = async () => s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
  const at = (v) => ({ x: box.x + tgt.x * v.zoom + v.x, y: box.y + tgt.y * v.zoom + v.y });
  const centre = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  let v = await vp(), a = at(v), zoom = v.zoom, n = 0;
  const drag = async (from, to) => { await s.page.mouse.move(from.x, from.y); await s.page.mouse.down(); await s.page.mouse.move(to.x, to.y, { steps: 8 }); await s.page.mouse.up(); await s.sleep(700); };
  while (zoom < Number(zFrom) && n < 200) { await s.page.mouse.move(a.x, a.y); await s.page.mouse.wheel(0, -40); await s.sleep(900); n++; zoom = (await s.state()).zoom; }
  v = await vp(); await drag(at(v), centre); a = centre;
  for (let i = 0; i < 40 && zoom < Number(zTo); i++) {
    await s.page.mouse.move(a.x, a.y); await s.page.mouse.wheel(0, -40); await s.sleep(900);
    const st = await s.state(); zoom = st.zoom;
    frames.push({ i, zoom, props: (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length, file: await s.shot(`gif-${String(i).padStart(2, "0")}-z${zoom}`) });
  }
} finally { fs.writeFileSync(path.join(s.OUT, "gif-frames.json"), JSON.stringify(frames, null, 1)); await s.close(); }
console.log("frames", frames.length, frames.map((f) => f.props).join(","));
