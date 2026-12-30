// AH-16: the same Before/After capture and measurement on a real React project (a copy of the owner's portfolio app without node_modules, assets and docs).
// Per state: a screenshot, counts (nodes, edges, JSX edges, labels, props labels), the scene's own cost figures, the JS heap, and overlap measures computed from the drawn geometry:
// props label against code cards, group headers, other labels (also props labels) and the routes of OTHER edges. Playwright harness; no real input devices.
// Usage: node large_states.mjs <extensionPath> <workspace> <outDir> [rootFile] [depth]
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outDir, rootFile = "PortfolioPage.tsx", depth = "2"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, rootFile, depth });
const metrics = () => s.frame.evaluate(() => {
  const dbg = window.__cogicWebglDebug, g = dbg.geometry(), labels = dbg.labels(), st = window.__cogicWebglStats;
  const el = document.querySelector(".canvasFlow"); const box = el.getBoundingClientRect(); const vp = g.viewport;
  const rectOf = (l) => { const cx = l.x * vp.zoom + vp.x + box.left, cy = l.y * vp.zoom + vp.y + box.top; return { left: cx - (l.w / 2) * vp.zoom, right: cx + (l.w / 2) * vp.zoom, top: cy - (l.h / 2) * vp.zoom, bottom: cy + (l.h / 2) * vp.zoom }; };
  const inView = (r) => r.right > box.left && r.left < box.right && r.bottom > box.top && r.top < box.bottom;
  const hit = (a, b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
  const nodeRect = (n) => ({ left: n.rect.x, top: n.rect.y, right: n.rect.x + n.rect.w, bottom: n.rect.y + n.rect.h });
  const cards = g.nodes.filter((n) => n.kind === "code" && n.alpha !== 0).map(nodeRect);
  const headers = g.nodes.filter((n) => (n.kind === "file" || n.kind === "folder") && n.alpha !== 0 && n.header).map((n) => ({ left: n.header.x ?? n.rect.x, top: n.header.y ?? n.rect.y, right: (n.header.x ?? n.rect.x) + (n.header.w ?? n.rect.w), bottom: (n.header.y ?? n.rect.y) + (n.header.h ?? 24) }));
  const segHitsRect = (a, b, r) => { // Liang-Barsky
    let t0 = 0, t1 = 1; const dx = b.x - a.x, dy = b.y - a.y;
    for (const [p, q] of [[-dx, a.x - r.left], [dx, r.right - a.x], [-dy, a.y - r.top], [dy, r.bottom - a.y]]) { if (p === 0) { if (q < 0) return false; } else { const t = q / p; if (p < 0) { if (t > t1) return false; if (t > t0) t0 = t; } else { if (t < t0) return false; if (t < t1) t1 = t; } } }
    return true;
  };
  const props = labels.filter((l) => Array.isArray(l.propsLines)), others = labels.filter((l) => !Array.isArray(l.propsLines));
  const allRects = props.map((l) => ({ l, r: rectOf(l) })); const propRects = allRects;  // the overlap measures cover EVERY props label of the project, in view or not
  let overCard = 0, overHeader = 0, overLabel = 0, overOtherEdge = 0;
  for (const { l, r } of propRects) {
    if (cards.some((c) => hit(r, c))) overCard++;
    if (headers.some((h) => hit(r, h))) overHeader++;
    if (others.some((o) => o.edgeId !== l.edgeId && hit(r, rectOf(o))) || propRects.some((p) => p.l !== l && hit(r, p.r))) overLabel++;
    if (g.edges.some((e) => e.id !== l.edgeId && e.points.some((p, i) => i > 0 && segHitsRect(e.points[i - 1], p, r)))) overOtherEdge++;
  }
  return {
    zoom: +vp.zoom.toFixed(4), lod: el.dataset.semanticLod, nodes: g.nodes.length, codeCards: g.nodes.filter((n) => n.kind === "code").length, edges: g.edges.length,
    jsxEdges: g.edges.filter((e) => /@@jsx@@$/.test(String(e.id))).length, labels: others.length, propsLabels: props.length, propsLabelsInView: allRects.filter((x) => inView(x.r)).length,
    overlap: { propsOverCards: overCard, propsOverGroupHeaders: overHeader, propsOverLabels: overLabel, propsOverOtherEdges: overOtherEdge },
    placement: st?.edgeWork?.labelPlacement ?? null, lastFrameMs: st?.lastFrameMs, buildEdges: st?.buildMs?.edges, buildLabels: st?.buildMs?.labels, drawCalls: st?.lastDrawCalls,
    heapUsedMb: performance.memory ? +(performance.memory.usedJSHeapSize / 1048576).toFixed(1) : null, sampleLabel: props[0] ? { x: props[0].x, y: props[0].y, w: props[0].w, h: props[0].h, rect: rectOf(props[0]), lines: props[0].propsLines } : null,
  };
});
const states = [];
const record = async (name, extra = {}) => { const m = await metrics(); states.push({ name, ...extra, ...m }); await s.shot(name); return m; };
const box = await s.canvas.boundingBox();
const toPage = (p, vp) => ({ x: box.x + p.x * vp.zoom + vp.x, y: box.y + p.y * vp.zoom + vp.y });
const viewport = () => s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
try {
  await record("L01-fit-zoomed-out");
  // the camera target: the place where JSX relations are densest (the same for Before and After: the routes do not depend on the feature)
  // JSX relations exist only at the Symbol layer; D2 draws every layer on the Symbol layout, so the world coordinates are the same in every layer: pin Symbol for a moment to read them
  await s.setView("Symbol"); await s.fit();
  const pts = (await s.frame.evaluate(() => window.__cogicWebglDebug.routes().filter((r) => /@@jsx@@$/.test(String(r.id)) && r.labelX != null).map((r) => ({ x: r.labelX, y: r.labelY }))));
  await s.setView("Auto"); await s.fit();
  const W = 760, H = 460;
  let best = null;
  for (const p of pts) { const n = pts.filter((q) => Math.abs(q.x - p.x) < W / 2 && Math.abs(q.y - p.y) < H / 2).length; if (!best || n > best.n) best = { ...p, n }; }
  // centre of the cluster, not just its densest point
  const near = pts.filter((q) => Math.abs(q.x - best.x) < W / 2 && Math.abs(q.y - best.y) < H / 2);
  const target = { x: near.reduce((a, q) => a + q.x, 0) / near.length, y: near.reduce((a, q) => a + q.y, 0) / near.length };
  let vp = await viewport();
  const anchor = toPage(target, vp);
  let n = 0, zoom = vp.zoom;
  const centre = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
  const stepTo = async (z) => {
    while (zoom < z && n < 200) { await s.page.mouse.move(anchor.x, anchor.y); await s.page.mouse.wheel(0, -40); await s.sleep(1000); n++; zoom = (await s.state()).zoom; }
    vp = await viewport();
    const p = toPage(target, vp);
    const err = Math.hypot(p.x - anchor.x, p.y - anchor.y);   // the point under the cursor must not move when zooming: the check of the coordinate formula
    await s.page.mouse.move(p.x, p.y); await s.page.mouse.down(); await s.page.mouse.move((p.x + centre.x) / 2, (p.y + centre.y) / 2, { steps: 6 }); await s.page.mouse.move(centre.x, centre.y, { steps: 6 }); await s.page.mouse.up(); await s.sleep(900);
    return err;
  };
  const targets = [["L02-before-threshold-z1.0", 1.0], ["L03-first-visible-z1.15", 1.15], ["L04-zoomed-in-z1.4", 1.4], ["L05-zoomed-in-z2.0", 2.0]];
  for (const [name, z] of targets) {
    const err = await stepTo(z);
    await record(name, { cameraTarget: target, anchorErrorPx: +err.toFixed(2), jsxClusterSize: near.length });
    // the next zoom step starts from the centred target
    anchor.x = centre.x; anchor.y = centre.y;
  }
  fs.writeFileSync(path.join(s.OUT, "large-metrics.json"), JSON.stringify({ extensionPath, workspaceSrc, rootFile, depth, jsxRoutes: pts.length, clusterCentre: target, clusterSize: near.length, states }, null, 1));
} catch (e) { console.error("ERROR", String(e?.message ?? e)); fs.writeFileSync(path.join(s.OUT, "large-metrics.json"), JSON.stringify({ error: String(e?.message ?? e), states }, null, 1)); }
finally { await s.close(); }
console.log(JSON.stringify(states.map((x) => ({ n: x.name, zoom: x.zoom, lod: x.lod, nodes: x.nodes, edges: x.edges, jsx: x.jsxEdges, labels: x.labels, props: x.propsLabels, inView: x.propsLabelsInView, ov: x.overlap, heap: x.heapUsedMb })), null, 0).slice(0, 1800));
