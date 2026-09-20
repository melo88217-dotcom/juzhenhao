import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'


const projectRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const privateDir = path.join(projectRoot, '.license-private')
const privateKeyPath = path.join(privateDir, 'ed25519-private.pem')
const publicKeyPath = path.join(projectRoot, 'electron', 'license-public-key.pem')

if (fs.existsSync(privateKeyPath) || fs.existsSync(publicKeyPath)) {
  console.error('授权密钥已存在。为防止旧激活码失效，本命令不会覆盖现有密钥。')
  process.exit(1)
}

const { privateKey, publicKey } = crypto.generateKeyPairSync('ed25519')
fs.mkdirSync(privateDir, { recursive: true, mode: 0o700 })
fs.writeFileSync(privateKeyPath, privateKey.export({ type: 'pkcs8', format: 'pem' }), { mode: 0o600 })
fs.writeFileSync(publicKeyPath, publicKey.export({ type: 'spki', format: 'pem' }), { mode: 0o644 })

console.log('授权密钥初始化完成。')
console.log(`私钥：${privateKeyPath}`)
console.log(`公钥：${publicKeyPath}`)
console.log('请备份私钥且不要发送给任何安装包使用者。')
