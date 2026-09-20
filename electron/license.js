import crypto from "node:crypto";
import fs from "node:fs";


export const LICENSE_PREFIX = "JZ1";
export const LICENSE_PRODUCT = "juzhenhao-local";


export class LicenseError extends Error {
  constructor(message, code = "invalid_license") {
    super(message);
    this.name = "LicenseError";
    this.code = code;
  }
}


export function deriveMachineCode(machineGuid) {
  const source = String(machineGuid || "").trim().toLowerCase();
  if (!source) throw new LicenseError("无法读取 Windows 机器标识。", "machine_id_unavailable");
  const digest = crypto.createHash("sha256").update(`${LICENSE_PRODUCT}:${source}`, "utf8").digest("hex").slice(0, 20).toUpperCase();
  return `ZY-${digest.match(/.{1,4}/g).join("-")}`;
}


export function parseWindowsMachineGuid(output) {
  const match = String(output || "").match(/MachineGuid\s+REG_\w+\s+([^\r\n]+)/i);
  if (!match?.[1]?.trim()) throw new LicenseError("Windows MachineGuid 读取失败。", "machine_id_unavailable");
  return match[1].trim();
}


export async function readWindowsMachineCode(execFileAsync, platform = process.platform) {
  if (platform !== "win32") throw new LicenseError("机器码激活目前只支持 Windows。", "unsupported_platform");
  let result;
  try {
    result = await execFileAsync("reg.exe", [
      "query",
      "HKLM\\SOFTWARE\\Microsoft\\Cryptography",
      "/v",
      "MachineGuid"
    ], { windowsHide: true, timeout: 10_000 });
  } catch (error) {
    throw new LicenseError(`无法读取 Windows 机器码：${error.message}`, "machine_id_unavailable");
  }
  return deriveMachineCode(parseWindowsMachineGuid(result.stdout));
}


export function verifyActivationCode(activationCode, { publicKey, machineCode, now = new Date() }) {
  const normalized = String(activationCode || "").replace(/\s+/g, "");
  if (!normalized || normalized.length > 4096) throw new LicenseError("请输入有效的激活码。", "malformed_code");
  const parts = normalized.split(".");
  if (parts.length !== 3 || parts[0] !== LICENSE_PREFIX) {
    throw new LicenseError("激活码格式不正确。", "malformed_code");
  }
  const [, encodedPayload, encodedSignature] = parts;
  let signature;
  let payload;
  try {
    signature = Buffer.from(encodedSignature, "base64url");
    payload = JSON.parse(Buffer.from(encodedPayload, "base64url").toString("utf8"));
  } catch {
    throw new LicenseError("激活码内容无法解析。", "malformed_code");
  }
  let verified = false;
  try {
    verified = crypto.verify(null, Buffer.from(encodedPayload, "utf8"), publicKey, signature);
  } catch {
    throw new LicenseError("激活码签名无法验证。", "invalid_signature");
  }
  if (!verified) throw new LicenseError("激活码签名无效。", "invalid_signature");
  if (payload?.version !== 1 || payload?.product !== LICENSE_PRODUCT) {
    throw new LicenseError("激活码不适用于此软件。", "wrong_product");
  }
  if (normalizeMachineCode(payload.machineCode) !== normalizeMachineCode(machineCode)) {
    throw new LicenseError("该激活码绑定的是另一台电脑。", "wrong_machine");
  }
  if (!payload.licenseId || !isValidDate(payload.issuedAt)) {
    throw new LicenseError("激活码授权信息不完整。", "invalid_payload");
  }
  if (payload.expiresAt !== null) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(payload.expiresAt || "")) {
      throw new LicenseError("激活码有效期格式不正确。", "invalid_payload");
    }
    const expiresAt = new Date(`${payload.expiresAt}T23:59:59.999+08:00`);
    if (Number.isNaN(expiresAt.getTime())) throw new LicenseError("激活码有效期无效。", "invalid_payload");
    if (now.getTime() > expiresAt.getTime()) throw new LicenseError("激活码已过期，请联系软件提供方。", "expired");
  }
  return { activationCode: normalized, payload };
}


export function readStoredLicense(licensePath, options) {
  if (!fs.existsSync(licensePath)) return { valid: false, error: "此电脑尚未激活。", code: "not_activated" };
  try {
    const stored = JSON.parse(fs.readFileSync(licensePath, "utf8"));
    const verified = verifyActivationCode(stored.activationCode, options);
    return { valid: true, ...verified, activatedAt: stored.activatedAt || null };
  } catch (error) {
    return {
      valid: false,
      error: error instanceof LicenseError ? error.message : "本机激活文件已损坏。",
      code: error instanceof LicenseError ? error.code : "invalid_license_file"
    };
  }
}


export function writeStoredLicense(licensePath, verifiedLicense) {
  const value = {
    version: 1,
    activationCode: verifiedLicense.activationCode,
    activatedAt: new Date().toISOString()
  };
  fs.writeFileSync(licensePath, `${JSON.stringify(value, null, 2)}\n`, { encoding: "utf8", mode: 0o600 });
  return value;
}


function normalizeMachineCode(value) {
  return String(value || "").trim().toUpperCase();
}


function isValidDate(value) {
  return typeof value === "string" && !Number.isNaN(Date.parse(value));
}
