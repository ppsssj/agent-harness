// Before/After screenshots with the same code, fixture, window and wheel steps. Playwright harness; no real input devices.
// Usage: node before_capture.mjs <extensionPath> <fixtureWorkspace> <outDir> [steps=28]; writes shots/zoom-NN-<lod>-z<zoom>.png every second step, states.json, and the Inspector view of the Card relation's source.
import fs from "node:fs";
import path from "node:path";
import { openCogic } from "./cogic_session.mjs";

const [extensionPath, workspaceSrc, outDir, stepsArg = "28"] = process.argv.slice(2);
const s = await openCogic({ extensionPath, workspaceSrc, outDir });
const states = [];
try {
  for (let i = 0; i <= Number(stepsArg); i++) {
    if (i > 0) await s.wheel(-40);
    if (i % 2 === 0) {
      const st = await s.state();
      const labels = (await s.labels()).filter((l) => Array.isArray(l.propsLines)).map((l) => ({ edgeId: l.edgeId, propsLines: l.propsLines }));
      states.push({ i, ...st, propsLabels: labels });
      await s.shot(`zoom-${String(i).padStart(2, "0")}-${st.lod}-z${st.zoom}`);
    }
  }
} finally {
  fs.writeFileSync(path.join(s.OUT, "states.json"), JSON.stringify(states, null, 1));
  await s.close();
}
console.log("states", states.length);
