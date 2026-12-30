// AH-17 aggregated-edge check on the dedicated fixture (Page.tsx: Header and Footer both render <Card>): real VS Code host, Playwright harness, no real input devices.
// Collapsing Page.tsx at the Symbol layer turns the relations of its functions into aggregated edges; those must carry no props label, the ordinary JSX edge (App -> Badge)
// must keep its label, and the Inspector must still list every relation behind the aggregate with its props.
// Usage: node aggregate_check.mjs <extensionPath> <fixtureWorkspace> <outDir>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah14/q3u2b/visual/cogic_session.mjs";

const [extensionPath, workspaceSrc, outDir] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir });
const log = { extensionPath, checks: [] };
const check = (id, pass, detail) => { log.checks.push({ id, pass: Boolean(pass), detail }); console.log((pass ? "PASS " : "FAIL ") + id + (pass ? "" : "  " + JSON.stringify(detail).slice(0, 400))); };
const geometry = () => s.frame.evaluate(() => window.__cogicWebglDebug.geometry());
const propsLabels = async () => (await s.labels()).filter((l) => Array.isArray(l.propsLines)).map((l) => ({ edgeId: l.edgeId, lines: l.propsLines }));
const nameOf = (g, id) => (g.nodes.find((n) => n.id === id)?.title ?? id).replace(/\(\)$/, "");
const tail = (id) => { const m = /([A-Za-z]+\.tsx):\d+$/.exec(id); return m ? m[1].replace(".tsx", "") : id; };
const keyOf = (g, edgeId) => { const m = /^calls:(.+?)->(.+?)@@jsx@@$/.exec(String(edgeId)); return m ? `${nameOf(g, m[1])}->${tail(m[2])}` : String(edgeId).slice(0, 40); };
const zoomIn = async (n, at) => { for (let i = 0; i < n; i++) await s.wheel(-40, at ? { at } : {}); };
try {
  // 1. expanded: three props labels
  await zoomIn(20);
  const g1 = await geometry();
  const exp = (await propsLabels()).map((l) => ({ key: keyOf(g1, l.edgeId), lines: l.lines })).sort((a, b) => a.key.localeCompare(b.key));
  log.expanded = exp; await s.shot("agg-1-expanded");
  const want = { "App->Badge": ['label="live"'], "Footer->Card": ['title="Footer"', 'tone="loud"'], "Header->Card": ['title="Header"', 'tone="calm"'] };
  check("AG1 expanded: the three single JSX relations carry their labels", exp.length === 3 && exp.every((l) => JSON.stringify(want[l.key]) === JSON.stringify(l.lines)), exp);
  const insExpanded = null;
  // 2. collapse Page.tsx at Fit (click its group header)
  await s.fit();
  const g2 = await geometry();
  const page = g2.nodes.find((n) => n.title === "Page.tsx");
  // the debug rectangles of nodes are frame-client pixels: page = client + (canvas page box - canvas client rect)
  const box = await s.canvas.boundingBox();
  const cr = await s.canvas.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top }; });
  const off = { x: box.x - cr.x, y: box.y - cr.y };
  const hx = off.x + page.header.x + page.header.w / 2, hy = off.y + page.header.y + page.header.h / 2;
  log.headerClick = { off, hx, hy, hit: await s.frame.evaluate(([x, y]) => window.__cogicWebglDebug.hitAt(x, y), [page.header.x + page.header.w / 2, page.header.y + page.header.h / 2]) };
  await s.page.mouse.click(hx, hy, { delay: 80 }); await s.sleep(3000);
  const g3 = await geometry();
  const collapsed = g3.nodes.find((n) => n.title === "Page.tsx");
  check("AG2 Page.tsx collapsed by a header click", collapsed?.collapsed === true, { collapsed: collapsed?.collapsed });
  const aggEdges = g3.edges.filter((e) => String(e.id).startsWith("aggregate:"));
  log.aggregateEdges = aggEdges.map((e) => ({ id: String(e.id).slice(0, 120), source: e.source, target: e.target }));
  check("AG3 aggregated edges exist (Page -> Card and App -> Page)", aggEdges.length >= 2, aggEdges.length);
  // zoom toward the Page -> Card aggregate badge so that it stays in view (its position at Fit, in canvas fractions)
  const fitLabels = await s.labels();
  const fitParts = (b) => { try { return JSON.parse(String(b.edgeId).replace(/^aggregate:/, "")); } catch { return []; } };
  const fitBadge = fitLabels.find((l) => l.badge && /^file:.*Page\.tsx/.test(String(fitParts(l)[1])));
  const cbox = await s.canvas.boundingBox();
  const at = fitBadge ? [(fitBadge.x * g3.viewport.zoom + g3.viewport.x) / cbox.width, (fitBadge.y * g3.viewport.zoom + g3.viewport.y) / cbox.height] : undefined;
  log.zoomAt = at;
  await zoomIn(20, at);
  const g4 = await geometry();
  const col = (await propsLabels()).map((l) => ({ key: keyOf(g4, l.edgeId), edgeId: String(l.edgeId).slice(0, 60), lines: l.lines }));
  log.collapsedLabels = col; await s.shot("agg-2-collapsed");
  check("AG4 aggregated edges carry no props label", col.every((l) => !String(l.edgeId).startsWith("aggregate:")) && col.every((l) => l.key === "App->Badge"), col);
  check("AG5 the ordinary JSX edge keeps its label", col.length === 1 && JSON.stringify(col[0].lines) === JSON.stringify(['label="live"']), col);
  const labelsAll = await s.labels();
  const badges = labelsAll.filter((l) => l.badge);
  log.badges = badges.map((b) => ({ edgeId: String(b.edgeId).slice(0, 60), count: b.count, x: b.x, y: b.y }));
  check("AG6 the aggregate badges are drawn (count of members shown)", badges.length >= 1 && badges.some((b) => b.count === 2), log.badges);
  // 3. Inspector: select the Page -> Card aggregate through its badge
  const parts = (b) => { try { return JSON.parse(String(b.edgeId).replace(/^aggregate:/, "")); } catch { return []; } };
  const target = badges.find((b) => /^file:.*Page\.tsx/.test(String(parts(b)[1]))) ?? badges[0];
  const vp = g4.viewport; const cb = await s.canvas.boundingBox();
  const cr2 = await s.canvas.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top }; });
  const client = { x: target.x * vp.zoom + vp.x, y: target.y * vp.zoom + vp.y };
  log.badgeClick = { target: String(target.edgeId).slice(0, 80), client, hit: await s.frame.evaluate(([x, y]) => window.__cogicWebglDebug.hitAt(x, y), [client.x + cr2.x, client.y + cr2.y]) };
  await s.page.mouse.click(cb.x + client.x, cb.y + client.y, { delay: 80 }); await s.sleep(2500);
  const relTab = s.frame.getByText(/^Relations\s*\d+/).first();
  if (await relTab.count()) { await relTab.click({ delay: 60 }); await s.sleep(1500); }
  const body = await s.frame.locator("body").innerText();
  const from = body.indexOf("AGGREGATED RELATIONS");
  const inspectorText = (from >= 0 ? body.slice(from, from + 1800) : "").split(String.fromCharCode(10)).map((x) => x.trimEnd()).join(String.fromCharCode(10)).split(/c:[/]dev[/]harness-runs[/][^/ ]+[/][^/ ]+[/]workspace/i).join("<ws>");
  const blocks = await s.frame.evaluate(() => [...document.querySelectorAll('[data-testid="jsx-props"]')].map((el) => [...el.querySelectorAll(".jsxPropsSite")].map((site) => [...site.querySelectorAll(".jsxProp")].map((p) => p.textContent?.replace(/\s+/g, " ").trim()))));
  log.inspector = { blocks, text: inspectorText }; await s.shot("agg-3-inspector");
  check("AG7 Inspector lists both relations behind the aggregate with their use sites", from >= 0 && /Header/.test(inspectorText) && /Footer/.test(inspectorText) && /Page\.tsx:4:10/.test(inspectorText) && /Page\.tsx:8:10/.test(inspectorText), inspectorText.slice(0, 300));
  log.observation = { propsBlocksInAggregateInspector: blocks.length };
} catch (e) { log.error = String(e?.message ?? e); console.error("ERROR", log.error); check("RUN no exception", false, log.error); }
finally { fs.writeFileSync(path.join(s.OUT, "aggregate-report.json"), JSON.stringify(log, null, 1)); await s.close(); }
console.log(`${log.checks.filter((c) => c.pass).length}/${log.checks.length} checks passed`);
