import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import test from 'node:test'


const shell = readFileSync(new URL('../src/components/AppShell.vue', import.meta.url), 'utf8')
const api = readFileSync(new URL('../src/api.ts', import.meta.url), 'utf8')

test('top bar exposes a visible confirmed logout control', () => {
  assert.match(shell, /class="logout-button"/)
  assert.match(shell, /后台私信监控会继续运行/)
  assert.match(shell, /@click="confirmLogout"/)
})

test('logout clears the stored session and returns to login', () => {
  assert.match(api, /removeItem\('zhiyamedia_token'\)/)
  assert.match(api, /removeItem\('zhiyamedia_user'\)/)
  assert.match(api, /window\.location\.assign\('\/login'\)/)
})
