import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import test from "node:test";

import {
  deriveMachineCode,
  LicenseError,
  parseWindowsMachineGuid,
  readStoredLicense,
  verifyActivationCode,
  writeStoredLicense
} from "./license.js";


const { privateKey, publicKey } = crypto.generateKeyPairSync("ed25519");
const machineCode = deriveMachineCode("6F9619FF-8B86-D011-B42D-00C04FC964FF");


function issueCode(overrides = {}) {
  const payload = {
    version: 1,
    product: "juzhenhao-local",
    licenseId: crypto.randomUUID(),
    machineCode,
    customer: "测试客户",
    issuedAt: "2026-09-19T00:00:00.000Z",
    expiresAt: null,
    ...overrides
  };
  const encoded = Buffer.from(JSON.stringify(payload), "utf8").toString("base64url");
  const signature = crypto.sign(null, Buffer.from(encoded, "utf8"), privateKey).toString("base64url");
  return `JZ1.${encoded}.${signature}`;
}


test("machine code is stable and does not reveal the original MachineGuid", () => {
  assert.equal(machineCode, deriveMachineCode("6f9619ff-8b86-d011-b42d-00c04fc964ff"));
  assert.match(machineCode, /^ZY(?:-[A-F0-9]{4}){5}$/);
  assert.ok(!machineCode.includes("6F9619FF"));
  assert.equal(
    parseWindowsMachineGuid("    MachineGuid    REG_SZ    6F9619FF-8B86-D011-B42D-00C04FC964FF\r\n"),
    "6F9619FF-8B86-D011-B42D-00C04FC964FF"
  );
});


test("signed activation code only works on its bound machine", () => {
  const code = issueCode();
  const valid = verifyActivationCode(code, { publicKey, machineCode, now: new Date("2026-09-20T00:00:00Z") });
  assert.equal(valid.payload.customer, "测试客户");
  assert.throws(
    () => verifyActivationCode(code, { publicKey, machineCode: deriveMachineCode("another-machine") }),
    (error) => error instanceof LicenseError && error.code === "wrong_machine"
  );
});


test("tampered and expired activation codes are rejected", () => {
  const code = issueCode();
  const parts = code.split(".");
  const tampered = `${parts[0]}.${parts[1].slice(0, -1)}A.${parts[2]}`;
  assert.throws(() => verifyActivationCode(tampered, { publicKey, machineCode }), LicenseError);
  const expired = issueCode({ expiresAt: "2026-09-18" });
  assert.throws(
    () => verifyActivationCode(expired, { publicKey, machineCode, now: new Date("2026-09-20T00:00:00Z") }),
    (error) => error instanceof LicenseError && error.code === "expired"
  );
});


test("stored license is revalidated instead of trusted as plain JSON", () => {
  const temporary = fs.mkdtempSync(path.join(os.tmpdir(), "zhiyamedia-license-test-"));
  const licensePath = path.join(temporary, "license.json");
  try {
    const verified = verifyActivationCode(issueCode(), { publicKey, machineCode });
    writeStoredLicense(licensePath, verified);
    assert.equal(readStoredLicense(licensePath, { publicKey, machineCode }).valid, true);
    const stored = JSON.parse(fs.readFileSync(licensePath, "utf8"));
    stored.activationCode = `${stored.activationCode}broken`;
    fs.writeFileSync(licensePath, JSON.stringify(stored), "utf8");
    assert.equal(readStoredLicense(licensePath, { publicKey, machineCode }).valid, false);
  } finally {
    fs.rmSync(temporary, { recursive: true, force: true });
  }
});
