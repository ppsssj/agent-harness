// Geometry fingerprint of the drawn graph (nodes, routes, labels) at fixed steps, for the Before/After regression check of AH-14 Q3 U2b. Playwright harness; no real input devices.
// Usage: node fingerprint.mjs <extensionPath> <fixtureWorkspace> <outFile> [policy] [paramsJson]
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./cogic_session.mjs";

const [extensionPath, workspaceSrc, outFile, policy = "adaptive", paramsArg = '{"fixedGeometry":"d2"}'] = process.argv.slice(2);
const r2 = (n) => (typeof n === "number" ? Math.round(n * 100) / 100 : n);
const s = await openCogic({ extensionPath, workspaceSrc, outDir: path.join(path.dirname(path.resolve(outFile)), "fp-" + path.basename(outFile, ".json")), policy, params: paramsArg === "null" ? null : JSON.parse(paramsArg) });
const steps = [];
async function snap(name) {
  const data = await s.frame.evaluate(() => {
    const dbg = window.__cogicWebglDebug, g = dbg.geometry();
    return { vp: g.viewport, nodes: g.nodes.map((n) => ({ id: n.id, kind: n.kind, alpha: n.alpha, rect: n.rect })), edges: g.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, points: e.points })), labels: dbg.labels() };
  });
  const st = await s.state();
  steps.push({
    name, ...st,
    nodes: data.nodes.map((n) => ({ id: n.id, kind: n.kind, alpha: r2(n.alpha), rect: [n.rect.x, n.rect.y, n.rect.w, n.rect.h].map(r2) })),
    edges: data.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, n: e.points.length, pts: e.points.map((p) => [r2(p.x), r2(p.y)]) })),
    labels: data.labels.filter((l) => !Array.isArray(l.propsLines)).map((l) => ({ edgeId: l.edgeId, x: r2(l.x), y: r2(l.y), w: r2(l.w), h: r2(l.h), badge: l.badge, count: l.count, shown: l.shown, covered: l.covered, zoomHidden: l.zoomHidden })),
    propsLabels: data.labels.filter((l) => Array.isArray(l.propsLines)).length,
  });
  await s.shot(name);
}
try {
  await snap("auto-fit");
  for (let i = 1; i <= 24; i++) { await s.wheel(-40); if (i % 2 === 0) await snap(`auto-in-${String(i).padStart(2, "0")}`); }
  for (const layer of ["Folder", "File", "Symbol"]) { await s.setView(layer); await s.fit(); await snap(`${layer.toLowerCase()}-fit`); await s.wheel(-40); await s.wheel(-40); await snap(`${layer.toLowerCase()}-in2`); }
  await s.setView("Auto");
} finally {
  fs.writeFileSync(path.resolve(outFile), JSON.stringify({ extensionPath, policy, steps }));
  await s.close();
}
console.log("fingerprint steps", steps.length);
