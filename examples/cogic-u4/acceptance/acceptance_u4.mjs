// Acceptance test for Cogic Q3 U4 (aggregated-relation Inspector shows the props of each relation on demand). Real VS Code host through the Playwright harness; no real input devices.
// Usage: node acceptance_u4.mjs <extensionPath> <fixtureWorkspace> <outDir> <baseline.json>      (compare mode; exit code 1 on any failed check)
//        CAPTURE_BASELINE=1 node acceptance_u4.mjs <extensionPath> <fixtureWorkspace> <outDir> <baseline.json>   (records the baseline from the START commit; no checks)
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "../../ah17/visual/rf_session.mjs";

const [extensionPath, workspaceSrc, outDir, baselineFile] = process.argv.slice(2);
const capture = process.env.CAPTURE_BASELINE === "1";
const s = await openCogic({ extensionPath, workspaceSrc, outDir, renderer: "webgl" });
const checks = [];
const check = (id, pass, detail) => { checks.push({ id, pass: Boolean(pass), detail }); console.log((pass ? "PASS " : "FAIL ") + id + (pass ? "" : "  " + JSON.stringify(detail).slice(0, 500))); };
const normPath = (t) => t.split(/c:[/]dev[/]harness-runs[/][^/ \n]+[/][^/ \n]+[/]workspace/i).join("<ws>");
const nl = String.fromCharCode(10);
const geometry = () => s.frame.evaluate(() => window.__cogicWebglDebug.geometry());
const clientOff = async () => { const cb = await s.canvas.boundingBox(); const cr = await s.canvas.evaluate((el) => { const r = el.getBoundingClientRect(); return { x: r.left, y: r.top }; }); return { cb, cr, off: { x: cb.x - cr.x, y: cb.y - cr.y } }; };
const PANEL = '[role="region"][aria-label="Aggregated relations"]';
// what the aggregated-relations panel shows now, member by member
const panelState = () => s.frame.evaluate((sel) => {
  const panel = document.querySelector(sel);
  if (!panel) return null;
  const members = [...panel.querySelectorAll('ul[aria-label="Original relations"] > li')].map((li) => {
    const ends = li.querySelector(".aggregateEnds")?.textContent.replace(/\s+/g, " ").trim() ?? "";
    const btn = [...li.querySelectorAll("button")].find((b) => (b.textContent ?? "").trim() === "Props");
    return { id: li.getAttribute("data-edge-id"), ends, name: (/^(.*?)(?:workspace|$)/.exec(ends)?.[1] ?? "").trim(), toggle: btn ? { expanded: btn.getAttribute("aria-expanded") } : null,
      blocks: li.querySelectorAll('[data-testid="jsx-props"]').length, sites: li.querySelectorAll(".jsxPropsSite").length,
      siteTexts: [...li.querySelectorAll(".jsxPropsSite")].map((x) => x.textContent.replace(/\s+/g, " ").trim()), text: li.innerText.split("\n").map((x) => x.trimEnd()).join("\n") };
  });
  return { panelBlocks: panel.querySelectorAll('[data-testid="jsx-props"]').length, members, text: panel.innerText.split("\n").map((x) => x.trimEnd()).join("\n") };
}, PANEL);
const strip = (st) => ({ ...st, text: normPath(st.text), members: st.members.map((m) => ({ ...m, id: normPath(m.id ?? ""), text: normPath(m.text), siteTexts: m.siteTexts.map(normPath) })) });
const withoutToggle = (text) => text.split(nl).filter((l) => l.trim() !== "Props").join(nl);
const nodeInspector = async (title) => {
  await s.fit(); const g = await geometry(); const n = g.nodes.find((x) => x.title === title); const { off } = await clientOff();
  await s.page.mouse.click(off.x + n.rect.x + n.rect.w / 2, off.y + n.rect.y + n.rect.h / 2, { delay: 80 }); await s.sleep(2500);
  const t = s.frame.getByText(/^Relations\s*\d+/).first(); if (await t.count()) { await t.click({ delay: 60 }); await s.sleep(1500); }
  return s.frame.evaluate(() => [...document.querySelectorAll('[data-testid="jsx-props"]')].map((el) => el.textContent.replace(/\s+/g, " ").trim()));
};
const report = { extensionPath, capture };
try {
  // the aggregate: collapse Page.tsx (header click), zoom toward the Page -> Card badge, click it
  await s.fit();
  let g = await geometry(); const page = g.nodes.find((n) => n.title === "Page.tsx"); const { cb, cr, off } = await clientOff();
  await s.page.mouse.click(off.x + page.header.x + page.header.w / 2, off.y + page.header.y + page.header.h / 2, { delay: 80 }); await s.sleep(3000);
  const parts = (l) => { try { return JSON.parse(String(l.edgeId).replace(/^aggregate:/, "")); } catch { return []; } };
  const isPageCard = (l) => l.badge && /^file:.*Page\.tsx/.test(String(parts(l)[1])) && /Card\.tsx/.test(String(parts(l)[2]));
  const fitBadge = (await s.labels()).find(isPageCard);
  if (!fitBadge) throw new Error("the Page -> Card aggregate badge was not found after collapsing Page.tsx");
  const at = [(fitBadge.x * g.viewport.zoom + g.viewport.x) / cb.width, (fitBadge.y * g.viewport.zoom + g.viewport.y) / cb.height];
  for (let i = 0; i < 20; i++) await s.wheel(-40, { at });
  g = await geometry();
  const badge = (await s.labels()).find(isPageCard);
  await s.page.mouse.click(cb.x + badge.x * g.viewport.zoom + g.viewport.x, cb.y + badge.y * g.viewport.zoom + g.viewport.y, { delay: 80 }); await s.sleep(2500);
  const initial = await panelState();
  if (!initial) throw new Error("the aggregated-relations panel did not open");
  await s.shot("u4-1-panel-initial");
  report.initial = strip(initial);
  if (capture) {
    report.appRelationsBlocks = await nodeInspector("App()");
    fs.writeFileSync(baselineFile, JSON.stringify({ panel: report.initial, appRelationsBlocks: report.appRelationsBlocks }, null, 1));
    console.log("baseline written", baselineFile, "members", initial.members.map((m) => m.name).join(","));
  } else {
    const base = JSON.parse(fs.readFileSync(baselineFile, "utf8"));
    const byName = (st, n) => st.members.find((m) => m.name === n);
    // U1 the panel is the same list as before and nothing is expanded by default
    check("U1 three relations listed, in the start commit's order", JSON.stringify(initial.members.map((m) => m.name)) === JSON.stringify(base.panel.members.map((m) => m.name)) && initial.members.length === 3, initial.members.map((m) => m.name));
    check("U2 nothing expanded by default: no props block anywhere in the panel", initial.panelBlocks === 0 && initial.members.every((m) => m.blocks === 0), { panelBlocks: initial.panelBlocks });
    check("U3 apart from the new toggles the panel text equals the start commit's", withoutToggle(normPath(initial.text)) === withoutToggle(base.panel.text), { now: withoutToggle(normPath(initial.text)).slice(0, 300) });
    // U4 which members get a toggle: only those whose use sites carry something to show
    const hasToggle = (n) => Boolean(byName(initial, n)?.toggle);
    check("U4 a toggle named Props (aria-expanded=false) on Header and Footer, none on Plain (no props, no spread, no children)", hasToggle("Header") && hasToggle("Footer") && !hasToggle("Plain") && byName(initial, "Header").toggle.expanded === "false" && byName(initial, "Footer").toggle.expanded === "false", initial.members.map((m) => [m.name, m.toggle]));
    // U5 expand Header: its two use sites, separately, in order; the others stay collapsed
    const li = (n) => s.frame.locator(`${PANEL} ul[aria-label="Original relations"] > li`, { hasText: new RegExp("^\\s*" + n) }).first();
    await li("Header").getByRole("button", { name: "Props", exact: true }).click({ delay: 60 }); await s.sleep(800);
    const afterHeader = await panelState(); await s.shot("u4-2-header-expanded");
    const H = byName(afterHeader, "Header"), F = byName(afterHeader, "Footer"), P = byName(afterHeader, "Plain");
    check("U5 Header: aria-expanded=true and one existing props list with one entry per use site (2)", H?.toggle?.expanded === "true" && H.blocks === 1 && H.sites === 2, { toggle: H?.toggle, blocks: H?.blocks, sites: H?.sites });
    check("U6 the sites are kept apart and in source order: first Header, then Header 2, each with tone", H?.siteTexts.length === 2 && /"Header"/.test(H.siteTexts[0]) && !/Header 2/.test(H.siteTexts[0]) && /"Header 2"/.test(H.siteTexts[1]) && H.siteTexts.every((t) => /tone/.test(t) && /"calm"/.test(t)), H?.siteTexts);
    check("U7 expanding one relation leaves the others collapsed and no merged block exists", F.toggle.expanded === "false" && F.blocks === 0 && P.blocks === 0 && afterHeader.panelBlocks === 1, { footer: F.toggle, panelBlocks: afterHeader.panelBlocks });
    // U8 Footer: the spread is shown by the same component
    await li("Footer").getByRole("button", { name: "Props", exact: true }).click({ delay: 60 }); await s.sleep(800);
    const afterFooter = await panelState(); await s.shot("u4-3-footer-expanded");
    const F2 = byName(afterFooter, "Footer");
    check("U8 Footer expanded: one site, title and the spread expression shown, Header stays expanded", F2.sites === 1 && /"Footer"/.test(F2.siteTexts[0]) && /\{\.\.\.extra\}/.test(F2.siteTexts[0]) && byName(afterFooter, "Header").toggle.expanded === "true" && afterFooter.panelBlocks === 2, { site: F2.siteTexts[0], panelBlocks: afterFooter.panelBlocks });
    // U9 collapse again
    await li("Header").getByRole("button", { name: "Props", exact: true }).click({ delay: 60 }); await li("Footer").getByRole("button", { name: "Props", exact: true }).click({ delay: 60 }); await s.sleep(800);
    const collapsed = await panelState();
    check("U9 collapsing hides the lists again; the panel is back to its initial text", collapsed.panelBlocks === 0 && collapsed.members.every((m) => m.toggle === null || m.toggle.expanded === "false") && normPath(collapsed.text) === normPath(initial.text), { panelBlocks: collapsed.panelBlocks });
    // U10 keyboard: a native button toggles with Enter
    await li("Footer").getByRole("button", { name: "Props", exact: true }).focus(); await s.page.keyboard.press("Enter"); await s.sleep(600);
    const kb = await panelState();
    check("U10 the toggle works from the keyboard (Enter)", byName(kb, "Footer").toggle.expanded === "true" && byName(kb, "Footer").blocks === 1, byName(kb, "Footer").toggle);
    // U11 the node Inspector's relations (existing JsxPropsList use) is unchanged
    const appBlocks = await nodeInspector("App()");
    report.appRelationsBlocks = appBlocks;
    check("U11 the Relations list of a selected node (App) shows the same props blocks as the start commit", JSON.stringify(appBlocks) === JSON.stringify(base.appRelationsBlocks) && appBlocks.length > 0, { now: appBlocks.length, was: base.appRelationsBlocks.length });
  }
} catch (e) { report.error = String(e?.message ?? e); check("RUN no exception", false, report.error); }
finally { report.checks = checks; fs.mkdirSync(path.resolve(outDir), { recursive: true }); fs.writeFileSync(path.join(s.OUT, "u4-report.json"), JSON.stringify(report, null, 1)); await s.close(); }
if (!capture) { const pass = checks.length > 0 && checks.every((c) => c.pass); console.log(`${checks.filter((c) => c.pass).length}/${checks.length} checks passed`); process.exitCode = pass ? 0 : 1; }
