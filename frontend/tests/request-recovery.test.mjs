import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'

const apiSource = readFileSync(new URL('../src/api.ts', import.meta.url), 'utf8')
const appSource = readFileSync(new URL('../src/App.vue', import.meta.url), 'utf8')
const launcherSource = readFileSync(new URL('../../scripts/dev-safe.cjs', import.meta.url), 'utf8')

test('API 请求具有超时并只对只读请求进行短暂重试', () => {
  assert.match(apiSource, /AbortController/)
  assert.match(apiSource, /REQUEST_TIMEOUT_MS/)
  assert.match(apiSource, /method === 'GET'/)
  assert.match(apiSource, /attempt < READ_RETRY_COUNT/)
  assert.match(apiSource, /请求超时/)
})

test('安全启动器不使用长期运行容易失稳的自动重载父进程', () => {
  assert.doesNotMatch(launcherSource, /'--reload'/)
  assert.match(launcherSource, /'--no-access-log'/)
  assert.match(launcherSource, /runtime-logs/)
  assert.match(launcherSource, /stdio: \['ignore', backendLog, backendLog\]/)
})

const shellSource = readFileSync(new URL('../src/components/AppShell.vue', import.meta.url), 'utf8')

test('状态轮询按空闲三分钟、执行中一分钟和消息三分钟调度', () => {
  assert.doesNotMatch(shellSource, /setInterval/)
  assert.match(shellSource, /IDLE_STATUS_INTERVAL_MS = 180_000/)
  assert.match(shellSource, /ACTIVE_STATUS_INTERVAL_MS = 60_000/)
  assert.match(shellSource, /MESSAGE_INTERVAL_MS = 180_000/)
  assert.match(shellSource, /taskStatusLoading/)
  assert.match(shellSource, /messageLoading/)
  assert.match(shellSource, /document\.hidden/)
  assert.match(shellSource, /clearStatusTimers/)
  assert.match(shellSource, /visibilitychange/)
})

test('网页从后台恢复或网络恢复时重新挂载当前业务页面', () => {
  assert.match(appSource, /visibilitychange/)
  assert.match(appSource, /window\.addEventListener\('online'/)
  assert.match(appSource, /recoveryKey\.value \+= 1/)
  assert.match(appSource, /:key="`\$\{route\.fullPath\}:\$\{recoveryKey\}`"/)
})
