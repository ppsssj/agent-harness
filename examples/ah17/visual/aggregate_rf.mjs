// AH-17: the aggregated-edge check of aggregate_check.mjs on the React Flow renderer (same fixture). Collapsing Page.tsx makes aggregated edges; they must carry no props label,
// the ordinary JSX edge keeps its label, and the Inspector lists the relations behind the aggregate (its text is compared with the Before build outside this script).
// Playwright harness, no real input devices. Usage: node aggregate_rf.mjs <extensionPath> <fixtureWorkspace> <outDir>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outDir] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, renderer: "reactflow" });
const log = { extensionPath, checks: [] };
const check = (id, pass, detail) => { log.checks.push({ id, pass: Boolean(pass), detail }); console.log((pass ? "PASS " : "FAIL ") + id + (pass ? "" : "  " + JSON.stringify(detail).slice(0, 400))); };
const propsLines = async () => (await s.labels()).map((l) => l.propsLines.join(" | ")).sort();
const rect = (sel, pick) => s.frame.evaluate(([q, p]) => { const els = [...document.querySelectorAll(q)]; const el = els.find((e) => new RegExp(p).test(e.getAttribute("data-id") ?? e.textContent ?? "")); if (!el) return null; const r = el.getBoundingClientRect(); return { left: r.left, top: r.top, width: r.width, height: r.height }; }, [sel, pick]);
try {
  for (let i = 0; i < 20; i++) await s.wheel(-40);
  const expanded = await propsLines();
  log.expanded = expanded; await s.shot("agg-rf-1-expanded");
  const want = ['label="live"', 'title="Footer" | tone="loud"', 'title="Header" | tone="calm"'].sort();
  check("AG1 expanded: the three single JSX relations carry their labels", JSON.stringify(expanded) === JSON.stringify(want), expanded);
  await s.fit();
  const cb = await s.canvas.boundingBox();
  const pg = await rect(".react-flow__node-fileGroup", "Page\.tsx");
  await s.page.mouse.click(cb.x + 0, cb.y + 0, { delay: 10 }).catch(() => {});
  // the frame-client rect of the group; page = client + (canvas page box - canvas client rect)
  const cr = await s.canvas.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top }; });
  const off = { x: cb.x - cr.x, y: cb.y - cr.y };
  await s.page.mouse.click(off.x + pg.left + 30, off.y + pg.top + 18, { delay: 80 }); await s.sleep(3000);
  const badgesFit = await s.frame.evaluate(() => [...document.querySelectorAll(".cgAggregateBadge")].map((b) => { const r = b.getBoundingClientRect(); return { text: b.textContent.trim().slice(0, 20), x: r.left + r.width / 2, y: r.top + r.height / 2 }; }));
  log.badgesAtFit = badgesFit;
  check("AG2 Page.tsx collapsed: aggregate badges appear (calls x2)", badgesFit.length >= 2 && badgesFit.every((b) => /×2/.test(b.text)), badgesFit);
  // zoom toward the lower badge (Page -> Card is the one lowest on the screen), so that both the badge and the ordinary edge stay in view
  const target = [...badgesFit].sort((a, b) => b.y - a.y)[0];
  const at = [(target.x - cr.x) / cb.width, (target.y - cr.y) / cb.height];
  for (let i = 0; i < 20; i++) await s.wheel(-40, { at });
  const collapsed = await propsLines();
  log.collapsedLabels = collapsed; await s.shot("agg-rf-2-collapsed");
  check("AG3 aggregated edges carry no props label (only labels of single JSX edges remain)", collapsed.every((l) => !/Header|Footer/.test(l)), collapsed);
  const badgesIn = await s.frame.evaluate(() => [...document.querySelectorAll(".cgAggregateBadge")].map((b) => { const r = b.getBoundingClientRect(); return { text: b.textContent.trim().slice(0, 20), x: r.left + r.width / 2, y: r.top + r.height / 2 }; }));
  check("AG4 the aggregate badges are still drawn", badgesIn.length >= 1, badgesIn);
  // Inspector of each aggregate; the one listing Header and Footer is the Page -> Card aggregate
  let found = null;
  for (const b of badgesIn) {
    await s.page.mouse.click(off.x + b.x, off.y + b.y, { delay: 80 }); await s.sleep(2000);
    const body = await s.frame.locator("body").innerText();
    const from = body.indexOf("AGGREGATED RELATIONS");
    if (from >= 0 && /Page\.tsx:4:10/.test(body.slice(from, from + 1800)) && /Page\.tsx:8:10/.test(body.slice(from, from + 1800))) { found = body.slice(from, from + 1800); break; }
  }
  const text = found ? found.split(String.fromCharCode(10)).map((x) => x.trimEnd()).join(String.fromCharCode(10)).split(/c:[/]dev[/]harness-runs[/][^/ ]+[/][^/ ]+[/]workspace/i).join("<ws>") : "";
  log.inspector = { text }; await s.shot("agg-rf-3-inspector");
  check("AG5 Inspector lists both relations behind the aggregate with their use sites", /Page\.tsx:4:10/.test(text) && /Page\.tsx:8:10/.test(text), text.slice(0, 300));
} catch (e) { log.error = String(e?.message ?? e); check("RUN no exception", false, log.error); }
finally { fs.writeFileSync(path.join(s.OUT, "aggregate-rf-report.json"), JSON.stringify(log, null, 1)); await s.close(); }
console.log(`${log.checks.filter((c) => c.pass).length}/${log.checks.length} checks passed`);
