import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const viewPath = new URL('../src/views/AccountsView.vue', import.meta.url)

test('补采后轮询命令并自动刷新账号数据', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /syncingCommands/)
  assert.match(source, /\/executors\/commands\/\$\{commandId\}/)
  assert.match(source, /setTimeout/)
  assert.match(source, /await load\(\)/)
  assert.match(source, /部分成功/)
})

test('抖音账号提供已发布作品全量核对入口', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /full_published=true/)
  assert.match(source, /> 全量核对</)
  assert.match(source, /account\.platform === 'douyin'/)
})
