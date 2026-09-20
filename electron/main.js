import { execFile, spawn } from "node:child_process";
import crypto from "node:crypto";
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { promisify } from "node:util";

import {
  app,
  BrowserWindow,
  clipboard,
  dialog,
  ipcMain,
  Menu,
  nativeImage,
  shell,
  Tray
} from "electron";

import {
  createSessionStorageScript,
  ensureRuntimeDirectories,
  loadOrCreateDesktopConfig,
  resolveDesktopRuntimePaths
} from "./runtime.js";
import {
  readStoredLicense,
  readWindowsMachineCode,
  verifyActivationCode,
  writeStoredLicense
} from "./license.js";


const APP_NAME = "致雅传媒矩阵管理平台";
const isSmokeTest = process.env.JUZHENHAO_SMOKE_TEST === "1";
const smokeResultPath = process.env.JUZHENHAO_SMOKE_RESULT || "";
const execFileAsync = promisify(execFile);
const licenseRequired = app.isPackaged || process.env.JUZHENHAO_REQUIRE_LICENSE === "1";

let mainWindow = null;
let activationWindow = null;
let tray = null;
let backendProcess = null;
let executorProcess = null;
let runtime = null;
let serviceUrl = "";
let quitting = false;
let activationMachineCode = "";
let activationPublicKey = "";
let activationError = "";
let activationResolve = null;
let licenseCheckTimer = null;

app.setName(APP_NAME);
app.setAppUserModelId("com.zhiyamedia.matrix.standalone");

if (process.env.JUZHENHAO_USER_DATA_DIR) {
  const customUserDataDir = path.resolve(process.env.JUZHENHAO_USER_DATA_DIR);
  fs.mkdirSync(customUserDataDir, { recursive: true });
  app.setPath("userData", customUserDataDir);
}

const hasSingleInstanceLock = app.requestSingleInstanceLock();
if (!hasSingleInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", showMainWindow);
  app.whenReady().then(startDesktopApp).catch(handleStartupFailure);
}

app.on("activate", showMainWindow);
app.on("window-all-closed", () => {
  // Monitoring stays alive in the tray when the visible window is closed.
});
app.on("before-quit", (event) => {
  if (quitting) return;
  event.preventDefault();
  quitting = true;
  if (licenseCheckTimer) clearInterval(licenseCheckTimer);
  shutdownChildren().finally(() => app.exit(0));
});


async function startDesktopApp() {
  runtime = resolveDesktopRuntimePaths({
    userDataDir: app.getPath("userData"),
    resourcesDir: process.resourcesPath,
    appDir: app.getAppPath(),
    isPackaged: app.isPackaged
  });
  ensureRuntimeDirectories(runtime);
  validateRuntimeFiles(runtime);
  registerActivationIpc();
  await ensureDesktopLicense();
  const { config } = loadOrCreateDesktopConfig(runtime);
  const desktopToken = cryptoToken();
  const port = await findAvailablePort();
  serviceUrl = `http://127.0.0.1:${port}`;

  backendProcess = startBackend(runtime, config, desktopToken, port);
  await waitForHealth(`${serviceUrl}/health`, backendProcess, 45_000);
  const executorCredentials = await bootstrapExecutor(desktopToken);
  executorProcess = startExecutor(runtime, executorCredentials);
  await waitForExecutor(desktopToken, executorProcess, 45_000);
  const adminSession = await authenticateDesktopAdmin(config);

  mainWindow = createMainWindow(serviceUrl);
  createTray();
  if (app.isPackaged && !isSmokeTest) {
    app.setLoginItemSettings({ openAtLogin: true, path: process.execPath });
  }
  startLicenseMonitor();
  await loadAuthenticatedApplication(mainWindow, serviceUrl, adminSession);

  if (!isSmokeTest) mainWindow.show();
  if (isSmokeTest) await runSmokeTest(desktopToken, config);
}


async function loadApplicationUrl(window, url) {
  try {
    await window.loadURL(url);
  } catch (error) {
    // Vue Router replaces the initial `/` navigation with `/login` when there
    // is no local session. Electron reports the superseded navigation as -3.
    if (error?.code === "ERR_ABORTED" && window.webContents.getURL().startsWith(url)) return;
    throw error;
  }
}


async function loadAuthenticatedApplication(window, url, session) {
  await loadApplicationUrl(window, `${url}/login`);
  await window.webContents.executeJavaScript(createSessionStorageScript(session));
  await loadApplicationUrl(window, url);
}


function validateRuntimeFiles(paths) {
  const required = [paths.backendExecutable, paths.executorExecutable, path.join(paths.staticDir, "index.html")];
  if (paths.isPackaged) required.push(paths.chromiumExecutable);
  if (licenseRequired) required.push(paths.licensePublicKeyPath, paths.activationHtmlPath, paths.activationPreloadPath);
  const missing = required.filter((item) => !fs.existsSync(item));
  if (missing.length) throw new Error(`安装资源不完整：${missing.join("；")}`);
}


async function ensureDesktopLicense() {
  if (!licenseRequired) return;
  activationMachineCode = await readWindowsMachineCode(execFileAsync);
  activationPublicKey = fs.readFileSync(runtime.licensePublicKeyPath, "utf8");
  const stored = readStoredLicense(runtime.licensePath, {
    publicKey: activationPublicKey,
    machineCode: activationMachineCode
  });
  if (stored.valid) return;
  activationError = stored.error;
  if (isSmokeTest) throw new Error(`桌面授权校验失败：${stored.error}`);
  await waitForActivation();
}


function registerActivationIpc() {
  if (ipcMain.listenerCount("license:get-state") > 0) return;
  ipcMain.handle("license:get-state", (event) => {
    assertActivationSender(event);
    return { machineCode: activationMachineCode, error: activationError };
  });
  ipcMain.handle("license:copy-machine-code", (event) => {
    assertActivationSender(event);
    clipboard.writeText(activationMachineCode);
    return { ok: true };
  });
  ipcMain.handle("license:activate", (event, activationCode) => {
    assertActivationSender(event);
    try {
      const verified = verifyActivationCode(activationCode, {
        publicKey: activationPublicKey,
        machineCode: activationMachineCode
      });
      writeStoredLicense(runtime.licensePath, verified);
      activationError = "";
      const resolve = activationResolve;
      activationResolve = null;
      setTimeout(() => {
        activationWindow?.destroy();
        activationWindow = null;
        resolve?.(verified.payload);
      }, 250);
      return {
        ok: true,
        customer: verified.payload.customer || "",
        expiresAt: verified.payload.expiresAt
      };
    } catch (error) {
      activationError = error.message || "激活失败。";
      return { ok: false, error: activationError };
    }
  });
  ipcMain.handle("license:quit", (event) => {
    assertActivationSender(event);
    app.quit();
  });
}


function assertActivationSender(event) {
  if (!activationWindow || event.sender.id !== activationWindow.webContents.id) {
    throw new Error("非法的激活请求。");
  }
}


function waitForActivation() {
  return new Promise((resolve) => {
    activationResolve = resolve;
    activationWindow = new BrowserWindow({
      title: `${APP_NAME} · 软件激活`,
      width: 680,
      height: 720,
      minWidth: 620,
      minHeight: 660,
      show: false,
      autoHideMenuBar: true,
      backgroundColor: "#071521",
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        preload: runtime.activationPreloadPath
      }
    });
    activationWindow.setMenu(null);
    activationWindow.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
    activationWindow.once("ready-to-show", () => activationWindow?.show());
    activationWindow.on("closed", () => {
      activationWindow = null;
      if (activationResolve && !quitting) app.quit();
    });
    void activationWindow.loadFile(runtime.activationHtmlPath).catch(handleStartupFailure);
  });
}


function startLicenseMonitor() {
  if (!licenseRequired || licenseCheckTimer) return;
  licenseCheckTimer = setInterval(() => {
    const status = readStoredLicense(runtime.licensePath, {
      publicKey: activationPublicKey,
      machineCode: activationMachineCode
    });
    if (status.valid || quitting) return;
    dialog.showErrorBox("软件授权已失效", `${status.error}\n\n软件将停止运行，请重新激活。`);
    app.quit();
  }, 5 * 60 * 1000);
  licenseCheckTimer.unref?.();
}


function startBackend(paths, config, desktopToken, port) {
  const args = paths.isPackaged
    ? ["--host", "127.0.0.1", "--port", String(port), "--static-dir", paths.staticDir]
    : [paths.backendScript, "--host", "127.0.0.1", "--port", String(port), "--static-dir", paths.staticDir];
  const environment = {
    ...process.env,
    APP_ENV: "production",
    APP_NAME,
    DATABASE_URL: sqliteUrl(paths.databasePath),
    JWT_SECRET: config.jwtSecret,
    MATRIX_ASSET_ENCRYPTION_KEY: config.matrixAssetEncryptionKey,
    BOOTSTRAP_ADMIN_USERNAME: config.adminUsername,
    BOOTSTRAP_ADMIN_PASSWORD: config.adminPassword,
    JWT_EXPIRE_MINUTES: "525600",
    SEED_DEMO_DATA: "false",
    STORAGE_PATH: paths.storageDir,
    CORS_ORIGINS: serviceUrl,
    SCHEDULER_ENABLED: "true",
    SCHEDULER_POLL_SECONDS: "30",
    APP_TIMEZONE: "Asia/Shanghai",
    DESKTOP_BOOTSTRAP_TOKEN: desktopToken
  };
  return spawnLogged(paths.backendExecutable, args, path.join(paths.logsDir, "backend.log"), environment, paths.workingDir);
}


function startExecutor(paths, credentials) {
  const args = paths.isPackaged ? [] : [paths.executorScript];
  const environment = {
    ...process.env,
    EXECUTOR_API_URL: `${serviceUrl}/api`,
    EXECUTOR_ID: credentials.id,
    EXECUTOR_TOKEN: credentials.token,
    EXECUTOR_NAME: credentials.name,
    EXECUTOR_BROWSER_MODE: "automated",
    EXECUTOR_POLL_SECONDS: "8",
    EXECUTOR_POLL_JITTER_SECONDS: "3",
    PROFILE_ROOT: paths.profileDir,
    CACHE_ROOT: paths.cacheDir,
    CHROME_EXECUTABLE_PATH: paths.chromiumExecutable || process.env.CHROME_EXECUTABLE_PATH || "",
    PYTHONPATH: paths.isPackaged ? "" : path.join(paths.appDir, "executor")
  };
  return spawnLogged(paths.executorExecutable, args, path.join(paths.logsDir, "executor.log"), environment, paths.workingDir);
}


function spawnLogged(executable, args, logPath, environment, cwd) {
  const log = fs.openSync(logPath, "a");
  const child = spawn(executable, args, {
    cwd,
    env: environment,
    windowsHide: true,
    stdio: ["ignore", log, log]
  });
  child.once("error", (error) => console.error(`[desktop] ${path.basename(executable)} failed: ${error.message}`));
  child.once("exit", (code) => console.log(`[desktop] ${path.basename(executable)} exited with ${code}`));
  return child;
}


async function bootstrapExecutor(desktopToken) {
  const response = await fetch(`${serviceUrl}/api/desktop/bootstrap-executor`, {
    method: "POST",
    headers: { "X-Desktop-Token": desktopToken }
  });
  if (!response.ok) throw new Error(`本机执行终端初始化失败 (${response.status})`);
  return response.json();
}


async function authenticateDesktopAdmin(config) {
  const form = new URLSearchParams({ username: config.adminUsername, password: config.adminPassword });
  const response = await fetch(`${serviceUrl}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: form
  });
  const payload = await response.json();
  if (!response.ok || !payload.access_token || !payload.user) {
    throw new Error(`本机管理会话初始化失败 (${response.status})`);
  }
  return payload;
}


async function waitForExecutor(desktopToken, child, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "";
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`执行终端提前退出 (${child.exitCode})`);
    try {
      const response = await fetch(`${serviceUrl}/api/desktop/status`, {
        headers: { "X-Desktop-Token": desktopToken }
      });
      const payload = await response.json();
      if (response.ok && payload.executor?.status === "online" && payload.executor?.last_heartbeat_at) return payload;
      lastError = `执行终端尚未发送心跳：${JSON.stringify(payload)}`;
    } catch (error) {
      lastError = error.message;
    }
    await delay(500);
  }
  throw new Error(`执行终端启动超时。${lastError}`);
}


async function waitForHealth(url, child, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  let lastError = "";
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`本机后台提前退出 (${child.exitCode})`);
    try {
      const response = await fetch(url);
      if (response.ok) return;
      lastError = `HTTP ${response.status}`;
    } catch (error) {
      lastError = error.message;
    }
    await delay(400);
  }
  throw new Error(`本机后台启动超时。${lastError}`);
}


function createMainWindow(url) {
  const window = new BrowserWindow({
    title: APP_NAME,
    width: 1480,
    height: 940,
    minWidth: 1120,
    minHeight: 720,
    show: false,
    autoHideMenuBar: true,
    backgroundColor: "#071521",
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });
  window.webContents.setWindowOpenHandler(({ url: requestedUrl }) => {
    if (/^https?:\/\//i.test(requestedUrl)) void shell.openExternal(requestedUrl);
    return { action: "deny" };
  });
  window.webContents.on("will-navigate", (event, requestedUrl) => {
    if (requestedUrl.startsWith(url)) return;
    event.preventDefault();
    if (/^https?:\/\//i.test(requestedUrl)) void shell.openExternal(requestedUrl);
  });
  window.on("close", (event) => {
    if (quitting || isSmokeTest) return;
    event.preventDefault();
    window.hide();
  });
  return window;
}


function createTray() {
  const icon = nativeImage.createFromDataURL(
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAQAAAC1+jfqAAAAJklEQVR42mNkYGD4z0ABYBxVSFUBCjAqGDRg1IBRA0YNGBUwGgAAjS8D/WMNWUAAAAAASUVORK5CYII="
  );
  tray = new Tray(icon);
  tray.setToolTip(`${APP_NAME} · 私信监控运行中`);
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: "打开管理平台", click: showMainWindow },
    { label: "打开数据目录", click: () => void shell.openPath(runtime.rootDir) },
    {
      label: "登录 Windows 后自动启动",
      type: "checkbox",
      checked: app.getLoginItemSettings().openAtLogin,
      click: (item) => app.setLoginItemSettings({ openAtLogin: item.checked, path: process.execPath })
    },
    { type: "separator" },
    { label: "彻底退出并停止监控", click: () => app.quit() }
  ]));
  tray.on("double-click", showMainWindow);
}


function showMainWindow() {
  if (activationWindow) {
    activationWindow.show();
    activationWindow.focus();
    return;
  }
  if (!mainWindow) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}


async function runSmokeTest(desktopToken, config) {
  const statusResponse = await fetch(`${serviceUrl}/api/desktop/status`, {
    headers: { "X-Desktop-Token": desktopToken }
  });
  const status = await statusResponse.json();
  const loginForm = new URLSearchParams({ username: config.adminUsername, password: config.adminPassword });
  const loginResponse = await fetch(`${serviceUrl}/api/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: loginForm
  });
  const login = await loginResponse.json();
  const ui = await mainWindow.webContents.executeJavaScript(`({
    title: document.title,
    pathname: window.location.pathname,
    hasStoredToken: Boolean(localStorage.getItem('zhiyamedia_token')),
    hasPasswordField: Boolean(document.querySelector('input[type="password"]')),
    bodyLength: document.body?.innerText?.length || 0
  })`);
  const chromium = await verifyBundledChromium();
  const xiaohongshuAcceptance = process.env.JUZHENHAO_XHS_ACCEPTANCE === "1"
    ? await verifyXiaohongshuMonitoring(login.access_token)
    : { ok: true, skipped: "not requested" };
  const result = {
    ok: statusResponse.ok
      && status.ok === true
      && Boolean(status.executor?.last_heartbeat_at)
      && loginResponse.ok
      && Boolean(login.access_token)
      && ui.pathname !== "/login"
      && ui.hasStoredToken
      && !ui.hasPasswordField
      && ui.bodyLength > 20
      && chromium.ok
      && xiaohongshuAcceptance.ok,
    serviceUrl,
    status,
    login: { ok: loginResponse.ok, username: login.user?.username || null },
    ui,
    chromium,
    xiaohongshuAcceptance,
    runtime: {
      rootDir: runtime.rootDir,
      databasePath: runtime.databasePath,
      profileDir: runtime.profileDir,
      chromiumExecutable: runtime.chromiumExecutable
    }
  };
  const serialized = `${JSON.stringify(result, null, 2)}\n`;
  console.log(`[desktop-smoke] ${JSON.stringify(result)}`);
  if (smokeResultPath) fs.writeFileSync(smokeResultPath, serialized, "utf8");
  app.quit();
}


async function verifyXiaohongshuMonitoring(accessToken) {
  const headers = { Authorization: `Bearer ${accessToken}` };
  const accountsResponse = await fetch(`${serviceUrl}/api/accounts`, { headers });
  if (!accountsResponse.ok) return { ok: false, error: `账号列表请求失败 (${accountsResponse.status})` };
  const accounts = (await accountsResponse.json()).filter((account) => (
    account.platform === "xiaohongshu" && account.login_valid && account.executor_id
  ));
  if (!accounts.length) return { ok: false, error: "没有可验收的已登录小红书账号" };

  const checks = [];
  for (const account of accounts) {
    const request = await fetch(`${serviceUrl}/api/accounts/${account.id}/sync`, { method: "POST", headers });
    const requestBody = await request.json();
    if (!request.ok) {
      checks.push({ accountId: account.id, ok: false, status: request.status, error: requestBody.detail || "检查请求失败" });
      continue;
    }
    const command = await waitForInteractionCommand(requestBody.command_id, headers, 180_000);
    const result = command.result || {};
    checks.push({
      accountId: account.id,
      ok: command.status === "completed"
        && result.completeness === "complete"
        && result.direct_message_scan_complete === true
        && result.private_message_scope === "xiaohongshu_web_chat",
      status: command.status,
      completeness: result.completeness || null,
      visibleConversations: result.visible_conversations ?? null,
      scannedConversations: result.scanned_conversations ?? null,
      skippedUnchangedConversations: result.skipped_unchanged_conversations ?? null,
      failedConversationCount: Array.isArray(result.failed_conversations) ? result.failed_conversations.length : null,
      newMessageCount: Array.isArray(result.messages) ? result.messages.length : null,
      directMessageScanComplete: result.direct_message_scan_complete === true,
      scope: result.private_message_scope || null,
      error: command.error_message || null
    });
  }
  return { ok: checks.length > 0 && checks.every((item) => item.ok), accountCount: accounts.length, checks };
}


async function waitForInteractionCommand(commandId, headers, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  let latest = null;
  while (Date.now() < deadline) {
    const response = await fetch(`${serviceUrl}/api/executors/commands/${commandId}`, { headers });
    latest = await response.json();
    if (!response.ok) throw new Error(`互动命令查询失败 (${response.status})`);
    if (["completed", "partial", "failed", "cancelled"].includes(latest.status)) return latest;
    await delay(1000);
  }
  throw new Error(`小红书私信检查超时，最后状态：${latest?.status || "unknown"}`);
}


async function verifyBundledChromium() {
  if (!runtime.chromiumExecutable) return { ok: true, skipped: "development runtime uses system Chrome" };
  const browserProfile = path.join(runtime.rootDir, "smoke-chromium-profile");
  try {
    const { stdout } = await execFileAsync(runtime.executorExecutable, [
      "--browser-self-test",
      "--chrome-executable",
      runtime.chromiumExecutable,
      "--profile-dir",
      browserProfile
    ], { windowsHide: true, timeout: 30_000, maxBuffer: 1024 * 1024 });
    const payload = JSON.parse(stdout.trim().split(/\r?\n/).at(-1));
    return { ...payload, executable: runtime.chromiumExecutable };
  } catch (error) {
    return {
      ok: false,
      executable: runtime.chromiumExecutable,
      error: error.message,
      stderr: String(error.stderr || "").slice(-2000)
    };
  }
}


async function shutdownChildren() {
  await stopChild(executorProcess);
  await stopChild(backendProcess);
  executorProcess = null;
  backendProcess = null;
}


async function stopChild(child) {
  if (!child || child.exitCode !== null || !child.pid) return;
  try {
    await execFileAsync("taskkill.exe", ["/PID", String(child.pid), "/T", "/F"], { windowsHide: true });
  } catch (error) {
    if (child.exitCode === null) console.error(`[desktop] unable to stop child ${child.pid}: ${error.message}`);
  }
}


async function findAvailablePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.once("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const address = server.address();
      const port = typeof address === "object" && address ? address.port : 0;
      server.close((error) => error ? reject(error) : resolve(port));
    });
  });
}


function sqliteUrl(databasePath) {
  return `sqlite:///${path.resolve(databasePath).replaceAll("\\", "/")}`;
}


function cryptoToken() {
  return crypto.randomBytes(32).toString("base64url");
}


function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}


async function handleStartupFailure(error) {
  console.error(`[desktop] startup failed: ${error.stack || error.message}`);
  const processState = {
    backendExitCode: backendProcess?.exitCode ?? null,
    executorExitCode: executorProcess?.exitCode ?? null
  };
  await shutdownChildren();
  if (isSmokeTest && smokeResultPath) {
    fs.writeFileSync(smokeResultPath, `${JSON.stringify({
      ok: false,
      error: error.stack || error.message,
      ...processState,
      runtime
    }, null, 2)}\n`, "utf8");
  }
  if (!isSmokeTest) dialog.showErrorBox(APP_NAME, `应用启动失败：${error.message}\n\n日志目录：${runtime?.logsDir || "未创建"}`);
  app.exit(1);
}
