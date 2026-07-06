import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const viewPath = new URL('../src/views/TasksView.vue', import.meta.url)

test('每条发布任务提供带二次确认的删除操作', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /async function removeTask/)
  assert.match(source, /window\.confirm\([^)]*删除[^)]*发布数据/s)
  assert.match(source, /apiFetch<void>\(`\/tasks\/\$\{task\.id\}`.*method: 'DELETE'/s)
  assert.match(source, /@click\.stop="removeTask\(task\)"/)
  assert.match(source, /<th>操作<\/th>/)
})
