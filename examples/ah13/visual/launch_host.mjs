// Starts a real VS Code Extension Development Host with the built Cogic extension on the fixture workspace.
// Usage: node launch_host.mjs <cogic-dir> <workspace> <code.exe> <scratch-dir>   (the cogic dir must be built: npm run build:all)
import path from "node:path";
import { pathToFileURL } from "node:url";
import fs from "node:fs";

const [cogic, workspace, codeExe, scratch] = process.argv.slice(2);
const { runTests } = await import(pathToFileURL(path.join(cogic, "node_modules", "@vscode", "test-electron", "out", "index.js")).href);
const here = path.dirname(new URL(import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1"));
fs.mkdirSync(scratch, { recursive: true });
process.env.AH13_WORKSPACE = workspace;
process.env.AH13_STOP_FILE = path.join(scratch, "STOP");
process.env.AH13_READY_FILE = path.join(scratch, "READY");
for (const f of [process.env.AH13_STOP_FILE, process.env.AH13_READY_FILE]) fs.rmSync(f, { force: true });
await runTests({
  vscodeExecutablePath: codeExe,
  extensionDevelopmentPath: cogic,
  extensionTestsPath: path.join(here, "host-runner.cjs"),
  launchArgs: [workspace, "--disable-extensions", "--disable-workspace-trust", "--skip-welcome", "--skip-release-notes", "--user-data-dir", path.join(scratch, "user-data"), "--extensions-dir", path.join(scratch, "extensions")],
});
