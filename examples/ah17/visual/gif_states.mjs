// AH-17: one screenshot per wheel step while zooming through the label threshold, camera anchored on the App -> Card relation; either renderer. Playwright harness; no real input devices.
// Usage: node gif_states.mjs <extensionPath> <fixtureWorkspace> <outDir> <renderer>
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./rf_session.mjs";

const [extensionPath, workspaceSrc, outDir, renderer = "webgl"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir, renderer });
const frames = [];
try {
  const cb = await s.canvas.boundingBox(); const cr = await s.canvas.evaluate((el) => { const b = el.getBoundingClientRect(); return { x: b.left, y: b.top }; });
  let a;
  if (renderer === "reactflow") a = await s.frame.evaluate(() => { const e = [...document.querySelectorAll(".react-flow__edge")].find((x) => /@@jsx@@/.test(x.getAttribute("data-testid") ?? "") && (x.getAttribute("data-testid") ?? "").includes("Card.tsx")); const r = e?.querySelector("path").getBoundingClientRect(); return { x: r.left + r.width / 2, y: r.top + r.height / 2 }; });
  else { const g = await s.frame.evaluate(() => window.__cogicWebglDebug.geometry().viewport); const rt = await s.frame.evaluate(() => window.__cogicWebglDebug.routes().filter((r) => /@@jsx@@$/.test(String(r.id)) && String(r.id).includes("Card.tsx")).map((r) => ({ x: r.labelX, y: r.labelY }))[0]); a = { x: cr.x + rt.x * g.zoom + g.x, y: cr.y + rt.y * g.zoom + g.y }; }
  const px = cb.x + (a.x - cr.x), py = cb.y + (a.y - cr.y);
  for (let i = 0; i < 26; i++) {
    await s.page.mouse.move(px, py); await s.page.mouse.wheel(0, -40); await s.sleep(900);
    if (i >= 10) { const st = await s.state(); frames.push({ i, zoom: st.zoom, props: (await s.labels()).filter((l) => Array.isArray(l.propsLines)).length, file: await s.shot(`gif-${String(i).padStart(2, "0")}-z${st.zoom}`) }); }
  }
} finally { fs.writeFileSync(path.join(s.OUT, "gif-frames.json"), JSON.stringify(frames, null, 1)); await s.close(); }
console.log(renderer, "frames", frames.length, frames.map((f) => f.props).join(","));
