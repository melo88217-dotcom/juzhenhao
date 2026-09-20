import crypto from "node:crypto";
import fs from "node:fs";
import path from "node:path";


export function resolveDesktopRuntimePaths({ userDataDir, resourcesDir, appDir, isPackaged }) {
  if (!userDataDir || !resourcesDir || !appDir) {
    throw new Error("Desktop runtime paths are incomplete.");
  }
  const rootDir = path.resolve(userDataDir);
  const resourceRoot = isPackaged ? path.resolve(resourcesDir) : path.resolve(appDir);
  return {
    rootDir,
    configDir: path.join(rootDir, "config"),
    configPath: path.join(rootDir, "config", "desktop.json"),
    licensePath: path.join(rootDir, "config", "license.json"),
    initialLoginPath: path.join(rootDir, "首次登录信息.txt"),
    dataDir: path.join(rootDir, "data"),
    databasePath: path.join(rootDir, "data", "zhiyamedia.db"),
    storageDir: path.join(rootDir, "storage"),
    profileDir: path.join(rootDir, "browser-profiles"),
    cacheDir: path.join(rootDir, "cache"),
    logsDir: path.join(rootDir, "logs"),
    staticDir: isPackaged ? path.join(resourceRoot, "frontend") : path.join(resourceRoot, "frontend", "dist"),
    backendExecutable: isPackaged
      ? path.join(resourceRoot, "backend", "ZhiyamediaBackend.exe")
      : path.join(resourceRoot, ".venv", "Scripts", "python.exe"),
    executorExecutable: isPackaged
      ? path.join(resourceRoot, "executor", "ZhiyamediaExecutorRuntime.exe")
      : path.join(resourceRoot, ".venv", "Scripts", "python.exe"),
    backendScript: isPackaged ? "" : path.join(resourceRoot, "backend", "desktop_server.py"),
    executorScript: isPackaged ? "" : path.join(resourceRoot, "executor", "runtime.py"),
    chromiumExecutable: isPackaged
      ? path.join(resourceRoot, "chromium", "chrome-win64", "chrome.exe")
      : "",
    licensePublicKeyPath: path.join(path.resolve(appDir), "electron", "license-public-key.pem"),
    activationHtmlPath: path.join(path.resolve(appDir), "electron", "activation.html"),
    activationPreloadPath: path.join(path.resolve(appDir), "electron", "activation-preload.cjs"),
    appDir: path.resolve(appDir),
    workingDir: resourceRoot,
    isPackaged
  };
}


export function createDesktopConfig() {
  return {
    version: 1,
    adminUsername: "admin",
    adminPassword: randomPassword(),
    jwtSecret: crypto.randomBytes(48).toString("base64url"),
    matrixAssetEncryptionKey: urlSafeBase64(crypto.randomBytes(32)),
    createdAt: new Date().toISOString()
  };
}


export function loadOrCreateDesktopConfig(runtime) {
  fs.mkdirSync(runtime.configDir, { recursive: true });
  if (fs.existsSync(runtime.configPath)) {
    return { config: JSON.parse(fs.readFileSync(runtime.configPath, "utf8")), created: false };
  }
  const config = createDesktopConfig();
  fs.writeFileSync(runtime.configPath, `${JSON.stringify(config, null, 2)}\n`, { encoding: "utf8", mode: 0o600 });
  const loginText = [
    "致雅传媒矩阵管理平台 - 首次登录信息",
    "",
    `用户名：${config.adminUsername}`,
    `初始密码：${config.adminPassword}`,
    "",
    "本文件只保存在当前 Windows 用户目录。请妥善保管，不要发送到公开群聊。",
    ""
  ].join("\r\n");
  fs.writeFileSync(runtime.initialLoginPath, loginText, { encoding: "utf8", mode: 0o600 });
  return { config, created: true };
}


export function ensureRuntimeDirectories(runtime) {
  for (const directory of [
    runtime.configDir,
    runtime.dataDir,
    runtime.storageDir,
    runtime.profileDir,
    runtime.cacheDir,
    runtime.logsDir
  ]) {
    fs.mkdirSync(directory, { recursive: true });
  }
}


export function createSessionStorageScript(session) {
  if (!session?.access_token || !session?.user) {
    throw new Error("Desktop session payload is incomplete.");
  }
  const token = JSON.stringify(String(session.access_token));
  const user = JSON.stringify(JSON.stringify(session.user));
  return `localStorage.setItem("zhiyamedia_token", ${token}); localStorage.setItem("zhiyamedia_user", ${user}); true;`;
}


function randomPassword() {
  return `Zy!${crypto.randomBytes(9).toString("base64url")}`;
}


function urlSafeBase64(buffer) {
  return buffer.toString("base64").replaceAll("+", "-").replaceAll("/", "_");
}
