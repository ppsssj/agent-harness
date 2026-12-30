// Frame-time sample v2 (AH-15): like frames.mjs (same zoom and pan script, same range) plus the scene's own cost figures and long tasks, because rAF intervals are clamped by the 60 Hz
// vertical sync (16.7 ms) on this PC and hide anything cheaper than a missed frame. Playwright harness; no real input devices.
// Usage: node frames2.mjs <extensionPath> <fixtureWorkspace> <outFile>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outFile] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(path.dirname(path.resolve(outFile)), "run-" + path.basename(outFile, ".json")) });
const read = () => s.frame.evaluate(() => { const st = window.__cogicWebglStats; return st ? { frames: st.frames, lastFrameMs: st.lastFrameMs, drawCalls: st.lastDrawCalls, buildEdges: st.buildMs.edges, buildLabels: st.buildMs.labels, buildTotal: st.buildMs.total, labelRefreshes: st.edgeWork?.labelRefreshes ?? null } : null; });
try {
  await s.frame.evaluate(() => { window.__ahLong = []; try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__ahLong.push(e.duration); }).observe({ entryTypes: ["longtask"] }); } catch { /* not supported */ } });
  const crossing = [];
  let prev = await read();
  for (let i = 0; i < 22; i++) {
    await s.wheel(-40);
    const st = await s.state(), cur = await read();
    crossing.push({ i, zoom: st.zoom, props: (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length, buildLabels: cur?.buildLabels, buildEdges: cur?.buildEdges, buildTotal: cur?.buildTotal, lastFrameMs: cur?.lastFrameMs });
    prev = cur;
  }
  await s.frame.evaluate(() => { window.__ahFrames = []; let last = performance.now(); const tick = (t) => { window.__ahFrames.push(t - last); last = t; window.__ahRaf = requestAnimationFrame(tick); }; window.__ahRaf = requestAnimationFrame(tick); });
  const box = await s.canvas.boundingBox();
  const cx = box.x + box.width * 0.45, cy = box.y + box.height * 0.45;
  const samples = [];
  const fastWheel = async (dy) => { await s.page.mouse.move(cx, cy); await s.page.mouse.wheel(0, dy); await s.sleep(70); samples.push(await read()); };
  for (let cycle = 0; cycle < 3; cycle++) {
    for (let i = 0; i < 6; i++) await fastWheel(-40);
    for (let i = 0; i < 6; i++) await fastWheel(40);
    await s.page.mouse.move(cx, cy); await s.page.mouse.down();
    for (let i = 0; i < 24; i++) { await s.page.mouse.move(cx + (i % 12) * 14 - (i >= 12 ? 168 : 0), cy + (i % 12) * 6 - (i >= 12 ? 72 : 0)); await s.sleep(40); if (i % 4 === 0) samples.push(await read()); }
    await s.page.mouse.up(); await s.sleep(300);
  }
  const deltas = await s.frame.evaluate(() => { cancelAnimationFrame(window.__ahRaf); return window.__ahFrames.slice(2); });
  const long = await s.frame.evaluate(() => window.__ahLong);
  const props = (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length;
  const sorted = [...deltas].sort((a, b) => a - b), q = (f) => sorted[Math.min(sorted.length - 1, Math.floor(f * sorted.length))];
  const nums = (key) => samples.map((x) => x?.[key]).filter((v) => typeof v === "number");
  const med = (a) => (a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null);
  const out = { extensionPath, propsLabelsAtEnd: props, frames: deltas.length, rafMedianMs: +q(0.5).toFixed(2), rafP95Ms: +q(0.95).toFixed(2), rafMaxMs: +sorted[sorted.length - 1].toFixed(2), rafOver50: deltas.filter((d) => d > 50).length,
    longTasks: long.length, longTaskMaxMs: long.length ? +Math.max(...long).toFixed(1) : 0,
    sceneLastFrameMedianMs: med(nums("lastFrameMs")), sceneLastFrameMaxMs: nums("lastFrameMs").length ? Math.max(...nums("lastFrameMs")) : null,
    sceneBuildLabelsMaxMs: nums("buildLabels").length ? Math.max(...nums("buildLabels")) : null, sceneBuildEdgesMaxMs: nums("buildEdges").length ? Math.max(...nums("buildEdges")) : null,
    sceneDrawCallsMedian: med(nums("drawCalls")), crossing };
  fs.writeFileSync(path.resolve(outFile), JSON.stringify(out));
  console.log(JSON.stringify({ frames: out.frames, raf: [out.rafMedianMs, out.rafP95Ms, out.rafMaxMs], long: out.longTasks, sceneFrame: [out.sceneLastFrameMedianMs, out.sceneLastFrameMaxMs], buildLabelsMax: out.sceneBuildLabelsMaxMs, props }));
} finally { await s.close(); }
