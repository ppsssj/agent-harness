// Frame-time sample for AH-14 Q3 U2b: the same scripted zoom and pan sequence in the zoom range where the props labels are visible. One run = one fresh host.
// Usage: node frames.mjs <extensionPath> <fixtureWorkspace> <outFile>. Playwright harness; no real input devices.
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./cogic_session.mjs";

const [extensionPath, workspaceSrc, outFile] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(path.dirname(path.resolve(outFile)), "fr-" + path.basename(outFile, ".json")) });
try {
  for (let i = 0; i < 22; i++) await s.wheel(-40);  // into the range where the labels are drawn (after: they are)
  const start = await s.state();
  await s.frame.evaluate(() => { window.__ahFrames = []; let last = performance.now(); const tick = (t) => { window.__ahFrames.push(t - last); last = t; window.__ahRaf = requestAnimationFrame(tick); }; window.__ahRaf = requestAnimationFrame(tick); });
  const box = await s.canvas.boundingBox();
  const cx = box.x + box.width * 0.45, cy = box.y + box.height * 0.45;
  const fastWheel = async (dy) => { await s.page.mouse.move(cx, cy); await s.page.mouse.wheel(0, dy); await s.sleep(70); };
  for (let cycle = 0; cycle < 3; cycle++) {
    for (let i = 0; i < 6; i++) await fastWheel(-40);
    for (let i = 0; i < 6; i++) await fastWheel(40);
    await s.page.mouse.move(cx, cy); await s.page.mouse.down();
    for (let i = 0; i < 24; i++) { await s.page.mouse.move(cx + (i % 12) * 14 - (i >= 12 ? 168 : 0), cy + (i % 12) * 6 - (i >= 12 ? 72 : 0)); await s.sleep(40); }
    await s.page.mouse.up(); await s.sleep(300);
  }
  const deltas = await s.frame.evaluate(() => { cancelAnimationFrame(window.__ahRaf); return window.__ahFrames.slice(2); });
  const end = await s.state();
  const sorted = [...deltas].sort((a, b) => a - b), q = (f) => sorted[Math.min(sorted.length - 1, Math.floor(f * sorted.length))];
  const labels = (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length;
  fs.writeFileSync(path.resolve(outFile), JSON.stringify({ extensionPath, start, end, propsLabelsAtEnd: labels, frames: deltas.length, medianMs: +q(0.5).toFixed(2), p95Ms: +q(0.95).toFixed(2), p99Ms: +q(0.99).toFixed(2), maxMs: +sorted[sorted.length - 1].toFixed(2), over50: deltas.filter((d) => d > 50).length }));
  console.log(JSON.stringify({ frames: deltas.length, median: q(0.5), p95: q(0.95), max: sorted[sorted.length - 1], over50: deltas.filter((d) => d > 50).length, labels }));
} finally { await s.close(); }
