import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
  createSessionStorageScript,
  ensureRuntimeDirectories,
  loadOrCreateDesktopConfig,
  resolveDesktopRuntimePaths
} from "./runtime.js";
import vm from "node:vm";


test("packaged desktop keeps mutable data outside the installation directory", () => {
  const runtime = resolveDesktopRuntimePaths({
    userDataDir: "C:\\Users\\tester\\AppData\\Roaming\\致雅传媒矩阵管理平台",
    resourcesDir: "C:\\Program Files\\致雅传媒矩阵管理平台\\resources",
    appDir: "C:\\Program Files\\致雅传媒矩阵管理平台\\resources\\app.asar",
    isPackaged: true
  });
  assert.equal(runtime.databasePath, path.join(runtime.rootDir, "data", "zhiyamedia.db"));
  assert.ok(!runtime.databasePath.startsWith("C:\\Program Files"));
  assert.ok(!runtime.licensePath.startsWith("C:\\Program Files"));
  assert.equal(
    runtime.chromiumExecutable,
    path.join("C:\\Program Files\\致雅传媒矩阵管理平台\\resources", "chromium", "chrome-win64", "chrome.exe")
  );
});


test("first run creates stable secrets and initial login information", () => {
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "zhiyamedia-desktop-test-"));
  try {
    const runtime = resolveDesktopRuntimePaths({
      userDataDir: temporary,
      resourcesDir: temporary,
      appDir: temporary,
      isPackaged: false
    });
    ensureRuntimeDirectories(runtime);
    const first = loadOrCreateDesktopConfig(runtime);
    const second = loadOrCreateDesktopConfig(runtime);
    assert.equal(first.created, true);
    assert.equal(second.created, false);
    assert.equal(second.config.jwtSecret, first.config.jwtSecret);
    assert.equal(Buffer.from(first.config.matrixAssetEncryptionKey, "base64url").length, 32);
    assert.match(fs.readFileSync(runtime.initialLoginPath, "utf8"), /初始密码/);
  } finally {
    fs.rmSync(temporary, { recursive: true, force: true });
  }
});


test("desktop session script stores token and user without executable injection", () => {
  const values = new Map();
  const localStorage = {
    setItem(key, value) { values.set(key, value); }
  };
  const session = {
    access_token: `token\"); globalThis.injected = true; //`,
    user: { username: "admin", display_name: `老板\"); globalThis.injected = true; //` }
  };
  const context = vm.createContext({ localStorage, injected: false });
  assert.equal(vm.runInContext(createSessionStorageScript(session), context), true);
  assert.equal(context.injected, false);
  assert.equal(values.get("zhiyamedia_token"), session.access_token);
  assert.deepEqual(JSON.parse(values.get("zhiyamedia_user")), session.user);
});
