// Runs INSIDE the VS Code extension host (loaded by launch_host.mjs). Opens the fixture file, opens the Cogic panel and then keeps the window alive until the
// stop file appears, so that screenshots and zoom input can be taken from outside. No AI, no network use of its own.
const fs = require("fs");
const path = require("path");
const vscode = require("vscode");

exports.run = async function run() {
  const stop = process.env.AH13_STOP_FILE;
  const ready = process.env.AH13_READY_FILE;
  const ws = process.env.AH13_WORKSPACE;
  const doc = await vscode.workspace.openTextDocument(vscode.Uri.file(path.join(ws, "src", "App.tsx")));
  await vscode.window.showTextDocument(doc);
  await vscode.commands.executeCommand("codegraph.open");
  fs.writeFileSync(ready, new Date().toISOString());
  const until = Date.now() + 30 * 60 * 1000;
  while (!fs.existsSync(stop) && Date.now() < until) {
    await new Promise((r) => setTimeout(r, 500));
  }
};
