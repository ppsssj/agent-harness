// AH-17 (from AH-16 large_states.mjs): the same Before/After capture and measurement on a real React project (a copy of the owner's portfolio app without node_modules, assets and docs).
// Per state: a screenshot, counts (nodes, edges, JSX edges, labels, props labels), the scene's own cost figures, the JS heap, and overlap measures computed from the drawn geometry:
// props label against code cards, group headers, other labels (also props labels) and the routes of OTHER edges. Playwright harness; no real input devices.
// Usage: node large_states.mjs <extensionPath> <workspace> <outDir> [rootFile] [depth]
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outDir, rootFile = "App.tsx", depth = "2", zoomsArg = "1.15,1.4"] = process.argv.slice(2);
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
  // every overlap measure twice: over ALL props labels of the project, and over the ones whose box is on the screen now (the readability that matters)
  const tally = () => ({ propsOverCards: 0, propsOverGroupHeaders: 0, propsOverLabels: 0, propsOverOtherEdges: 0 });
  const all = tally(), shown = tally();
  for (const { l, r } of propRects) {
    const here = inView(r);
    const flags = {
      propsOverCards: cards.some((c) => hit(r, c)),
      propsOverGroupHeaders: headers.some((h) => hit(r, h)),
      propsOverLabels: others.some((o) => o.edgeId !== l.edgeId && hit(r, rectOf(o))) || propRects.some((p) => p.l !== l && hit(r, p.r)),
      propsOverOtherEdges: g.edges.some((e) => e.id !== l.edgeId && e.points.some((p, i) => i > 0 && segHitsRect(e.points[i - 1], p, r))),
    };
    for (const k of Object.keys(flags)) if (flags[k]) { all[k]++; if (here) shown[k]++; }
  }
  const overCard = all.propsOverCards, overHeader = all.propsOverGroupHeaders, overLabel = all.propsOverLabels, overOtherEdge = all.propsOverOtherEdges;
  return {
    zoom: +vp.zoom.toFixed(4), lod: el.dataset.semanticLod, nodes: g.nodes.length, codeCards: g.nodes.filter((n) => n.kind === "code").length, edges: g.edges.length,
    jsxEdges: g.edges.filter((e) => /@@jsx@@$/.test(String(e.id))).length, labels: others.length, propsLabels: props.length, propsLabelsInView: allRects.filter((x) => inView(x.r)).length,
    overlap: { propsOverCards: overCard, propsOverGroupHeaders: overHeader, propsOverLabels: overLabel, propsOverOtherEdges: overOtherEdge }, overlapInView: shown,
    placement: st?.edgeWork?.labelPlacement ?? null, lastFrameMs: st?.lastFrameMs, buildEdges: st?.buildMs?.edges, buildLabels: st?.buildMs?.labels, drawCalls: st?.lastDrawCalls,
    heapUsedMb: performance.memory ? +(performance.memory.usedJSHeapSize / 1048576).toFixed(1) : null, sampleLabel: props[0] ? { x: props[0].x, y: props[0].y, w: props[0].w, h: props[0].h, rect: rectOf(props[0]), lines: props[0].propsLines } : null,
  };
});
const states = [];
const record = async (name, extra = {}) => { const m = await metrics(); states.push({ name, ...extra, ...m }); await s.shot(name); return m; };
const box = await s.canvas.boundingBox();
const viewport = () => s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport);
const zoomsWanted = zoomsArg.split(",").map(Number);
// Dense-condition search: the project's props labels exist only while the zoom is readable, so zoom in once (anywhere), read every props label's world position, then pick the window
// (the size of the canvas at the wanted zoom) that holds the MOST props labels. The camera is then moved there for each wanted zoom. The number of nodes is irrelevant to this choice.
try {
  await record("D01-fit-zoomed-out");
  let n = 0, zoom = (await s.state()).zoom;
  while (zoom < 1.4 && n < 120) { await s.wheel(-40); n++; zoom = (await s.state()).zoom; }
  const props = (await s.labels()).filter((l) => Array.isArray(l.propsLines)).map((l) => ({ x: l.x, y: l.y, w: l.w, h: l.h, lines: l.propsLines.length }));
  const windows = {};
  const pick = (z) => {
    const W = box.width / z, H = box.height / z; let best = { count: 0, cx: 0, cy: 0 };
    for (const p of props) { const inside = props.filter((q) => Math.abs(q.x - p.x) <= W / 2 - 40 && Math.abs(q.y - p.y) <= H / 2 - 40); if (inside.length > best.count) best = { count: inside.length, cx: inside.reduce((a, q) => a + q.x, 0) / inside.length, cy: inside.reduce((a, q) => a + q.y, 0) / inside.length }; }
    return best;
  };
  // Before has no props labels to search: it takes the camera windows found on After (WINDOWS_FROM = that run's dense-metrics.json), so both builds look at the same place
  const fixed = process.env.WINDOWS_FROM ? JSON.parse(fs.readFileSync(process.env.WINDOWS_FROM, "utf-8")).windows : null;
  for (const z of zoomsWanted) windows[z] = fixed ? fixed[z] : pick(z);
  await s.fit();
  for (const z of zoomsWanted) {
    const w = windows[z];
    if (!w.count) { states.push({ name: "D-z" + z, skipped: "no props labels" }); continue; }
    await s.fit();
    let vp = await viewport(); let zoomNow = vp.zoom, steps = 0;
    const toPage = (p, v) => ({ x: box.x + p.x * v.zoom + v.x, y: box.y + p.y * v.zoom + v.y });
    const anchor = toPage({ x: w.cx, y: w.cy }, vp);
    while (zoomNow < z && steps < 200) { await s.page.mouse.move(anchor.x, anchor.y); await s.page.mouse.wheel(0, -40); await s.sleep(900); steps++; zoomNow = (await s.state()).zoom; }
    vp = await viewport();
    const at = toPage({ x: w.cx, y: w.cy }, vp), centre = { x: box.x + box.width / 2, y: box.y + box.height / 2 };
    await s.page.mouse.move(at.x, at.y); await s.page.mouse.down(); await s.page.mouse.move(centre.x, centre.y, { steps: 10 }); await s.page.mouse.up(); await s.sleep(1200);
    await record("D-z" + z, { windowChosen: w, propsLabelsInProject: props.length });
  }
  fs.writeFileSync(path.join(s.OUT, "dense-metrics.json"), JSON.stringify({ extensionPath, workspaceSrc, rootFile, depth, propsLabelsInProject: props.length, windows, states }, null, 1));
} catch (e) { console.error("ERROR", String(e?.message ?? e)); fs.writeFileSync(path.join(s.OUT, "dense-metrics.json"), JSON.stringify({ error: String(e?.message ?? e), states }, null, 1)); }
finally { await s.close(); }
console.log(JSON.stringify(states.map((x) => ({ n: x.name, zoom: x.zoom, props: x.propsLabels, inView: x.propsLabelsInView, ov: x.overlap, skipped: x.skipped })), null, 0).slice(0, 1800));
