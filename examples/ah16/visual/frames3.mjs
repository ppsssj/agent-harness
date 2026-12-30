// AH-16 performance sample: like frames2.mjs (same zoom and pan script) plus the memory and the object counts, on any workspace. The camera is brought to the zoom TARGET by wheel steps (the zoom does not
// depend on the feature, so Before and After take the same path), then the same scripted zoom cycles and pan are run. Playwright harness; no real input devices.
// Usage: node frames3.mjs <extensionPath> <workspace> <outFile> <rootFile> <depth> <zoomTarget>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outFile, rootFile = "App.tsx", depth = "2", zoomTarget = "1.4"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(path.dirname(path.resolve(outFile)), "run-" + path.basename(outFile, ".json")), rootFile, depth });
const read = () => s.frame.evaluate(() => { const st = window.__cogicWebglStats; return st ? { lastFrameMs: st.lastFrameMs, drawCalls: st.lastDrawCalls, buildEdges: st.buildMs.edges, buildLabels: st.buildMs.labels, buildTotal: st.buildMs.total, heapMb: performance.memory ? performance.memory.usedJSHeapSize / 1048576 : null } : null; });
const counts = () => s.frame.evaluate(() => { const d = window.__cogicWebglDebug, g = d.geometry(), l = d.labels(); return { nodes: g.nodes.length, edges: g.edges.length, jsxEdges: g.edges.filter((e) => /@@jsx@@$/.test(String(e.id))).length, labels: l.filter((x) => !Array.isArray(x.propsLines)).length, propsLabels: l.filter((x) => Array.isArray(x.propsLines)).length }; });
try {
  await s.frame.evaluate(() => { window.__ahLong = []; try { new PerformanceObserver((l) => { for (const e of l.getEntries()) window.__ahLong.push(e.duration); }).observe({ entryTypes: ["longtask"] }); } catch { /* not supported */ } });
  let n = 0, zoom = (await s.state()).zoom;
  const heap0 = (await read())?.heapMb;
  if (process.env.CLUSTER) {
    // the camera goes to the densest cluster of JSX relations, by the same rule as large_states.mjs (identical for Before and After)
    const b0 = await s.canvas.boundingBox();
    await s.setView("Symbol"); await s.fit();
    const pts = await s.frame.evaluate(() => window.__cogicWebglDebug.routes().filter((r) => /@@jsx@@$/.test(String(r.id)) && r.labelX != null).map((r) => ({ x: r.labelX, y: r.labelY })));
    await s.setView("Auto"); await s.fit();
    let best = null;
    for (const p of pts) { const c = pts.filter((q) => Math.abs(q.x - p.x) < 380 && Math.abs(q.y - p.y) < 230).length; if (!best || c > best.c) best = { ...p, c }; }
    const near = pts.filter((q) => Math.abs(q.x - best.x) < 380 && Math.abs(q.y - best.y) < 230);
    const tgt = { x: near.reduce((a, q) => a + q.x, 0) / near.length, y: near.reduce((a, q) => a + q.y, 0) / near.length };
    const vp0 = await s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
    const anchor = { x: b0.x + tgt.x * vp0.zoom + vp0.x, y: b0.y + tgt.y * vp0.zoom + vp0.y };
    while (zoom < Number(zoomTarget) && n < 200) { await s.page.mouse.move(anchor.x, anchor.y); await s.page.mouse.wheel(0, -40); await s.sleep(1000); n++; zoom = (await s.state()).zoom; }
    const vp1 = await s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
    const p1 = { x: b0.x + tgt.x * vp1.zoom + vp1.x, y: b0.y + tgt.y * vp1.zoom + vp1.y }, ctr = { x: b0.x + b0.width / 2, y: b0.y + b0.height / 2 };
    await s.page.mouse.move(p1.x, p1.y); await s.page.mouse.down(); await s.page.mouse.move(ctr.x, ctr.y, { steps: 10 }); await s.page.mouse.up(); await s.sleep(900);
  } else {
    while (zoom < Number(zoomTarget) && n < 200) { await s.wheel(-40); n++; zoom = (await s.state()).zoom; }
  }
  const at = await counts();
  await s.frame.evaluate(() => { window.__ahFrames = []; let last = performance.now(); const tick = (t) => { window.__ahFrames.push(t - last); last = t; window.__ahRaf = requestAnimationFrame(tick); }; window.__ahRaf = requestAnimationFrame(tick); });
  const box = await s.canvas.boundingBox(); const cx = box.x + box.width * 0.45, cy = box.y + box.height * 0.45;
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
  const heapEnd = (await read())?.heapMb;
  const sorted = [...deltas].sort((a, b) => a - b), q = (f) => sorted[Math.min(sorted.length - 1, Math.floor(f * sorted.length))];
  const nums = (k) => samples.map((x) => x?.[k]).filter((v) => typeof v === "number");
  const med = (a) => (a.length ? [...a].sort((x, y) => x - y)[Math.floor(a.length / 2)] : null);
  const out = { extensionPath, workspaceSrc, zoomTarget: Number(zoomTarget), wheelStepsToTarget: n, zoomReached: zoom, counts: at, countsAtEnd: await counts(), frames: deltas.length,
    rafMedianMs: +q(0.5).toFixed(2), rafP95Ms: +q(0.95).toFixed(2), rafMaxMs: +sorted[sorted.length - 1].toFixed(2), rafOver50: deltas.filter((d) => d > 50).length, longTasks: long.length, longTaskMaxMs: long.length ? +Math.max(...long).toFixed(1) : 0,
    sceneLastFrameMedianMs: med(nums("lastFrameMs")), sceneLastFrameMaxMs: Math.max(...nums("lastFrameMs")), sceneBuildEdgesMaxMs: Math.max(...nums("buildEdges")), sceneBuildLabelsMaxMs: Math.max(...nums("buildLabels")), sceneBuildTotalMaxMs: Math.max(...nums("buildTotal")),
    sceneDrawCallsMedian: med(nums("drawCalls")), heapStartMb: heap0 == null ? null : +heap0.toFixed(1), heapEndMb: heapEnd == null ? null : +heapEnd.toFixed(1), heapMaxMb: +Math.max(...nums("heapMb")).toFixed(1) };
  fs.writeFileSync(path.resolve(outFile), JSON.stringify(out));
  console.log(JSON.stringify({ steps: n, zoom, counts: at, raf: [out.rafMedianMs, out.rafP95ms ?? out.rafP95Ms, out.rafMaxMs], scene: [out.sceneLastFrameMedianMs, out.sceneLastFrameMaxMs], buildEdgesMax: out.sceneBuildEdgesMaxMs, draw: out.sceneDrawCallsMedian, heap: [out.heapStartMb, out.heapMaxMb] }));
} finally { await s.close(); }
