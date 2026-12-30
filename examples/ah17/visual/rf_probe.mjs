import { openCogic } from "./rf_session.mjs";
const [ext, ws, out, root, depth] = process.argv.slice(2);
const s = await openCogic({ extensionPath: ext, workspaceSrc: ws, outDir: out, renderer: "reactflow", rootFile: root, depth });
try {
  console.log("fit", JSON.stringify(await s.state()), "nodes", await s.frame.locator(".react-flow__node").count());
  for (let i = 0; i < 12; i++) await s.wheel(-40);
  console.log("after 12 wheel", JSON.stringify(await s.state()));
} finally { await s.close(); }
