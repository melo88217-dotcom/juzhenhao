import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'


const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const privateDir = path.join(projectRoot, '.license-private')
const privateKeyPath = path.join(privateDir, 'ed25519-private.pem')
const publicKeyPath = path.join(projectRoot, 'electron', 'license-public-key.pem')
const issuedPath = path.join(privateDir, 'issued-licenses.jsonl')
const args = parseArgs(process.argv.slice(2))

if (!fs.existsSync(privateKeyPath)) {
  console.error('未找到授权私钥，请先运行 npm run license:keygen。')
  process.exit(1)
}
if (!fs.existsSync(publicKeyPath)) {
  console.error('未找到安装包公钥，请先恢复 electron/license-public-key.pem。')
  process.exit(1)
}
if (!/^ZY(?:-[A-F0-9]{4}){5}$/.test(args.machineCode)) {
  console.error('机器码格式不正确，应类似 ZY-1234-ABCD-5678-EF90-1234。')
  process.exit(1)
}
if (args.expiresAt !== null && !isValidExpiry(args.expiresAt)) {
  console.error('到期日格式不正确，请使用 YYYY-MM-DD。')
  process.exit(1)
}

const payload = {
  version: 1,
  product: 'juzhenhao-local',
  licenseId: crypto.randomUUID(),
  machineCode: args.machineCode,
  customer: args.customer,
  issuedAt: new Date().toISOString(),
  expiresAt: args.expiresAt
}
const encodedPayload = Buffer.from(JSON.stringify(payload), 'utf8').toString('base64url')
const privateKey = fs.readFileSync(privateKeyPath, 'utf8')
const signatureBuffer = crypto.sign(null, Buffer.from(encodedPayload, 'utf8'), privateKey)
const publicKey = fs.readFileSync(publicKeyPath, 'utf8')
if (!crypto.verify(null, Buffer.from(encodedPayload, 'utf8'), publicKey, signatureBuffer)) {
  console.error('授权私钥与安装包公钥不匹配，已停止签发。')
  process.exit(1)
}
const signature = signatureBuffer.toString('base64url')
const activationCode = `JZ1.${encodedPayload}.${signature}`
const record = { ...payload, activationCode }
fs.appendFileSync(issuedPath, `${JSON.stringify(record)}\n`, { encoding: 'utf8', mode: 0o600 })

console.log(`客户：${payload.customer || '未填写'}`)
console.log(`机器码：${payload.machineCode}`)
console.log(`有效期：${payload.expiresAt || '永久'}`)
console.log('激活码：')
console.log(activationCode)


function parseArgs(values) {
  const result = { machineCode: '', customer: '', expiresAt: null }
  for (let index = 0; index < values.length; index += 1) {
    const value = values[index]
    if (value === '--machine-code') result.machineCode = String(values[++index] || '').trim().toUpperCase()
    else if (value === '--customer') result.customer = String(values[++index] || '').trim().slice(0, 100)
    else if (value === '--expires') result.expiresAt = String(values[++index] || '').trim()
    else {
      console.error(`未知参数：${value}`)
      process.exit(1)
    }
  }
  if (!result.machineCode) {
    console.error('必须提供 --machine-code。')
    process.exit(1)
  }
  return result
}


function isValidExpiry(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false
  return !Number.isNaN(new Date(`${value}T23:59:59.999+08:00`).getTime())
}
