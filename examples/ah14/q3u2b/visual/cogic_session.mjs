// Opens the real Cogic extension in a real VS Code Extension Development Host through the owner's Playwright harness (the launch, settings, quick-open flow, window size and
// Fit Graph are those of e2e/b7-adaptive/layers.mjs). The window is driven through the page (Playwright), never through the PC's real mouse or keyboard.
// Nothing is written outside outDir. playwright-core is read from the owner's sandbox.
import fs from "node:fs";
import path from "node:path";
import { createRequire } from "node:module";

const require = createRequire("file:///C:/dev/cogic-vscode-sandbox/tools/x.mjs");
const { _electron: electron } = require("playwright-core");
export const VSCODE = "C:/Users/tt/AppData/Local/Programs/Microsoft VS Code/Code.exe";
export const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export async function openCogic({ extensionPath, workspaceSrc, outDir, policy = "adaptive", params = { fixedGeometry: "d2" }, depth = "2", rootFile = "App.tsx", video = false }) {
  const OUT = path.resolve(outDir);
  fs.rmSync(OUT, { recursive: true, force: true });
  fs.mkdirSync(path.join(OUT, "shots"), { recursive: true });
  const userData = path.join(OUT, "user-data"), workspace = path.join(OUT, "workspace");
  fs.mkdirSync(path.join(userData, "User"), { recursive: true });
  fs.cpSync(path.resolve(workspaceSrc), workspace, { recursive: true });
  const settings = {
    "workbench.startupEditor": "none", "telemetry.telemetryLevel": "off", "update.mode": "none", "extensions.autoUpdate": false, "window.restoreWindows": "none",
    "window.commandCenter": false, "git.enabled": false, "chat.disableAIFeatures": true, "workbench.secondarySideBar.defaultVisibility": "hidden",
    "cogic.experimental.renderer": "webgl", "cogic.experimental.semanticZoomPolicy": policy,
  };
  if (params) settings["cogic.experimental.adaptiveParams"] = params;
  fs.writeFileSync(path.join(userData, "User", "settings.json"), JSON.stringify(settings));
  const app = await electron.launch({
    executablePath: VSCODE,
    args: [workspace, `--extensionDevelopmentPath=${path.resolve(extensionPath)}`, `--user-data-dir=${userData}`, `--extensions-dir=${path.join(OUT, "extensions")}`, "--disable-workspace-trust",
      "--disable-extension=vscode.typescript-language-features", "--skip-welcome", "--skip-release-notes", "--disable-telemetry"],
    env: { ...process.env, VSCODE_SKIP_PRELAUNCH: "1" }, timeout: 60000,
    ...(video ? { recordVideo: { dir: path.join(OUT, "video"), size: { width: 1280, height: 720 } } } : {}),
  });
  const page = await app.firstWindow();
  await page.waitForSelector(".monaco-workbench", { timeout: 60000 });
  await app.evaluate(({ BrowserWindow }) => { const w = BrowserWindow.getAllWindows()[0]; if (w.isMaximized()) w.unmaximize(); w.setBounds({ x: 0, y: 0, width: 1900, height: 1000 }); });
  await sleep(3000);
  const quick = async (key, text, row) => {
    await page.keyboard.press(key);
    const input = page.locator(".quick-input-widget input.input"); await input.waitFor({ state: "visible", timeout: 15000 });
    await input.fill(text); await sleep(900);
    await page.locator(".quick-input-widget .quick-input-list-row", { hasText: row }).first().waitFor({ timeout: 15000 });
    await page.keyboard.press("Enter"); await sleep(1500);
  };
  await quick("Control+P", rootFile, rootFile);
  await page.keyboard.press("Control+B");
  await quick("Control+Shift+P", ">Cogic: Open Editor Panel", "Cogic: Open Editor Panel");
  let frame;
  for (let i = 0; i < 60 && !frame; i++) { for (const f of page.frames()) if (f.url().startsWith("vscode-webview://") && await f.locator('select[aria-label="Graph depth"]').count()) frame = f; if (!frame) await sleep(1000); }
  if (!frame) throw new Error("no Cogic webview");
  await frame.locator('select[aria-label="Graph depth"]').selectOption(depth);
  await sleep(1500);
  const gen = frame.getByRole("button", { name: "Generate" });
  if (await gen.count()) await gen.first().click({ delay: 60 });
  const canvas = frame.locator('[data-renderer="webgl"] canvas').first();
  await canvas.waitFor({ timeout: 60000 });
  await sleep(6000);
  await canvas.click({ position: { x: 8, y: 8 }, delay: 60 });
  await sleep(500);
  await quick("Control+Shift+P", ">View: Toggle Maximize Editor Group", "Toggle Maximize Editor Group");
  await sleep(2500);
  const fit = async () => { await frame.locator('button[title="Fit Graph"]').click({ delay: 60 }); await sleep(2200); };
  await fit();
  const wheel = async (dy, { alt = false, at = [0.42, 0.40] } = {}) => {
    const box = await canvas.boundingBox();
    await page.mouse.move(box.x + box.width * at[0], box.y + box.height * at[1]);
    if (alt) await page.keyboard.down("Alt");
    await page.mouse.wheel(0, dy);
    if (alt) await page.keyboard.up("Alt");
    await sleep(1100);
  };
  const state = () => frame.evaluate(() => {
    const g = window.__cogicWebglDebug.geometry();
    const el = document.querySelector(".canvasFlow");
    return { zoom: +g.viewport.zoom.toFixed(4), lod: el?.dataset.semanticLod ?? null };
  });
  const labels = () => frame.evaluate(() => window.__cogicWebglDebug.labels());
  const shot = async (name) => { const f = path.join(OUT, "shots", name + ".png"); await page.screenshot({ path: f }); return f; };
  const setView = async (name) => { await frame.locator(`.viewOptions [data-view="${name.toLowerCase()}"]`).click({ delay: 60 }); await sleep(2500); };
  return { app, page, frame, canvas, quick, fit, wheel, state, labels, shot, setView, OUT, sleep, close: () => app.close().catch(() => {}) };
}

