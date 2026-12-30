// AH-17 (from AH-16 export_probe.mjs, renderer choice added): does the on-screen props label state leak into the exports? Same export procedure as the owner's e2e/b7-adaptive/stage3-export-formats-smoke.mjs (the save dialog is replaced by a fixed path
// inside the output folder, the Export panel is operated through the page). Playwright harness; no real input devices.
// Usage: node export_probe.mjs <extensionPath> <workspace> <outDir> [rootFile]
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outDir, rootFile = "App.tsx", renderer = "webgl"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, rootFile, renderer });
const press = async (name, exact = false) => { const l = s.frame.getByRole("button", { name: exact ? name : new RegExp(name, "i") }); if (!(await l.count())) return false; await l.first().dispatchEvent("click"); return true; };
const exportAs = async (name, output, fmtRe) => {
  const out = path.join(s.OUT, name);
  await s.app.evaluate(({ dialog }, target) => { dialog.showSaveDialog = async () => ({ canceled: false, filePath: target }); }, out);
  await press("Download", true); await s.sleep(1500);
  await s.frame.getByText(output, { exact: false }).first().dispatchEvent("click").catch(() => {}); await s.sleep(500);
  if (fmtRe) { const f = s.frame.getByText(fmtRe, { exact: true }); if (await f.count()) await f.first().dispatchEvent("click"); await s.sleep(400); }
  await press("Save…", true);
  for (let k = 0; k < 40 && !fs.existsSync(out); k++) await s.sleep(500);
  await s.sleep(1200); await press("Close Export|Cancel"); await s.sleep(1000);
  return fs.existsSync(out) ? out : null;
};
const propsCount = async () => (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length;
const report = { states: [] };
try {
  for (const [name, zoomSteps] of [["zoomedOut", 0], ["zoomedIn", 22]]) {
    await s.fit();
    for (let i = 0; i < zoomSteps; i++) await s.wheel(-40);
    const st = await s.state();
    const before = await propsCount();
    const jpg = await exportAs(`${name}.jpg`, "Graph Snapshot", "JPG");
    const html = await exportAs(`${name}.html`, "Analysis Report", null);
    const svg = await exportAs(`${name}.svg`, "Graph Snapshot", "SVG");
    const after = await propsCount();
    const htmlText = html ? fs.readFileSync(html, "utf8") : "";
    const svgText = svg ? fs.readFileSync(svg, "utf8") : "";
    const needles = ["more props", ": 2 values", "sites ·", "+ spread"];
    report.states.push({ name, ...st, propsLabelsOnScreenBefore: before, propsLabelsOnScreenAfter: after, jpg, jpgBytes: jpg ? fs.statSync(jpg).size : null,
      html, htmlBytes: html ? htmlText.length : null, svg, svgBytes: svg ? svgText.length : null,
      htmlHas: Object.fromEntries(needles.map((n) => [n, htmlText.includes(n)])), svgHas: Object.fromEntries(needles.map((n) => [n, svgText.includes(n)])) });
    await s.shot(`after-export-${name}`);
  }
} catch (e) { report.error = String(e?.message ?? e); console.error("ERROR", report.error); }
finally { fs.writeFileSync(path.join(s.OUT, "export-report.json"), JSON.stringify(report, null, 1)); await s.close(); }
console.log(JSON.stringify(report.states.map((x) => ({ n: x.name, zoom: x.zoom, onScreen: [x.propsLabelsOnScreenBefore, x.propsLabelsOnScreenAfter], jpg: x.jpgBytes, html: x.htmlBytes, svg: x.svgBytes, htmlHas: x.htmlHas, svgHas: x.svgHas }))), report.error ?? "");
