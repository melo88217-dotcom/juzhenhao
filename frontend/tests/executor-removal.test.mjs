import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const viewPath = new URL('../src/views/ExecutorsView.vue', import.meta.url)

test('停用后的执行终端提供带确认的移除操作', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /async function removeExecutor/)
  assert.match(source, /apiFetch\(`\/executors\/\$\{node\.id\}`.*method: 'DELETE'/s)
  assert.match(source, /v-if="!node\.enabled"[^>]*@click="removeExecutor\(node\)"/)
  assert.match(source, /自动解除.*账号绑定/)
})
