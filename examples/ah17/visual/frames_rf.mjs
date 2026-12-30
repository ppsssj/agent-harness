// AH-17 performance sample for React Flow (and, for the same measures, WebGL): the zoom/pan script of frames3.mjs without the WebGL-only scene figures.
// Per run: rAF deltas (median, p95, max, frames over 50 ms), long tasks (count, max, total), JS heap, DOM element count, props labels drawn. Playwright harness; no real input devices.
// Usage: node frames_rf.mjs <extensionPath> <workspace> <outFile> <rootFile> <depth> <zoomTarget> <renderer>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outFile, rootFile = "App.tsx", depth = "2", zoomTarget = "1.4", renderer = "reactflow"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(path.dirname(path.resolve(outFile)), "run-" + path.basename(outFile, ".json")), rootFile, depth, renderer });
const read = () => s.frame.evaluate(() => ({ heapMb: performance.memory ? performance.memory.usedJSHeapSize / 1048576 : null, dom: document.getElementsByTagName("*").length }));
try {
  await s.frame.evaluate(() => { window.__ahLong = []; try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__ahLong.push(e.duration); }).observe({ entryTypes: ["longtask"] }); } catch { /* not supported */ } });
  let n = 0, zoom = (await s.state()).zoom;
  while (zoom < Number(zoomTarget) && n < 200) { await s.wheel(-40); n++; zoom = (await s.state()).zoom; }
  const atTarget = { props: (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length, ...(await read()) };
  await s.shot("at-target");
  await s.frame.evaluate(() => { window.__ahFrames = []; let last = performance.now(); const tick = (t) => { window.__ahFrames.push(t - last); last = t; window.__ahRaf = requestAnimationFrame(tick); }; window.__ahRaf = requestAnimationFrame(tick); });
  const box = await s.canvas.boundingBox(); const cx = box.x + box.width * 0.45, cy = box.y + box.height * 0.45;
  const samples = [];
  const fast = async (dy) => { await s.page.mouse.move(cx, cy); await s.page.mouse.wheel(0, dy); await s.sleep(70); samples.push(await read()); };
  for (let cycle = 0; cycle < 3; cycle++) {
    for (let i = 0; i < 6; i++) await fast(-40);
    for (let i = 0; i < 6; i++) await fast(40);
    await s.page.mouse.move(cx, cy); await s.page.mouse.down();
    for (let i = 0; i < 24; i++) { await s.page.mouse.move(cx + (i % 12) * 14 - (i >= 12 ? 168 : 0), cy + (i % 12) * 6 - (i >= 12 ? 72 : 0)); await s.sleep(40); if (i % 4 === 0) samples.push(await read()); }
    await s.page.mouse.up(); await s.sleep(300);
  }
  const deltas = await s.frame.evaluate(() => { cancelAnimationFrame(window.__ahRaf); return window.__ahFrames.slice(2); });
  const long = await s.frame.evaluate(() => window.__ahLong);
  const sorted = [...deltas].sort((a, b) => a - b), q = (f) => sorted[Math.min(sorted.length - 1, Math.floor(f * sorted.length))];
  const nums = (k) => samples.map((x) => x[k]).filter((v) => typeof v === "number");
  const out = { renderer, extensionPath, workspaceSrc, zoomTarget: Number(zoomTarget), zoomReached: zoom, steps: n, atTarget, frames: deltas.length,
    rafMedianMs: +q(0.5).toFixed(2), rafP95Ms: +q(0.95).toFixed(2), rafMaxMs: +sorted[sorted.length - 1].toFixed(2), rafOver50: deltas.filter((d) => d > 50).length,
    longTasks: long.length, longTaskMaxMs: long.length ? +Math.max(...long).toFixed(1) : 0, longTaskTotalMs: +long.reduce((a, b) => a + b, 0).toFixed(1),
    heapMaxMb: +Math.max(...nums("heapMb")).toFixed(1), heapEndMb: +nums("heapMb").slice(-1)[0].toFixed(1), domMax: Math.max(...nums("dom")) };
  fs.writeFileSync(path.resolve(outFile), JSON.stringify(out));
  console.log(JSON.stringify({ renderer, zoom, atTarget, raf: [out.rafMedianMs, out.rafP95Ms, out.rafMaxMs, out.rafOver50], long: [out.longTasks, out.longTaskMaxMs], heap: out.heapMaxMb, dom: out.domMax }));
} finally { await s.close(); }
