import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const viewPath = new URL('../src/views/AccountsView.vue', import.meta.url)
const apiPath = new URL('../src/api.ts', import.meta.url)

test('评论私信检查后轮询命令并刷新状态', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /syncingCommands/)
  assert.match(source, /\/executors\/commands\/\$\{commandId\}/)
  assert.match(source, /setTimeout/)
  assert.match(source, /await load\(\)/)
  assert.match(source, /消息检查部分完成/)
})

test('账号页只提供评论私信检查，不提供视频全量核对', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /检查消息/)
  assert.doesNotMatch(source, /full_published=true/)
  assert.doesNotMatch(source, /> 全量核对</)
})

test('账号管理支持按账号分组筛选', async () => {
  const source = await readFile(viewPath, 'utf8')

  assert.match(source, /const groupName = ref\(''\)/)
  assert.match(source, /const groupOptions = computed/)
  assert.match(source, /account\.group_name === groupName\.value/)
  assert.match(source, /v-model="groupName"/)
  assert.match(source, />全部分组</)
})

test('添加和修改账号弹窗不会因拖选文字到遮罩层而关闭', async () => {
  const source = await readFile(viewPath, 'utf8')
  const accountFormBackdrop = source.match(/<div v-if="showCreate \|\| editingAccount"[^>]*>/)?.[0] ?? ''

  assert.match(accountFormBackdrop, /class="modal-backdrop"/)
  assert.doesNotMatch(accountFormBackdrop, /@click\.self="closeForm"/)
  assert.match(source, /aria-label="关闭" @click="closeForm"/)
  assert.match(source, />取消<\/button>/)
})

test('修改账号通过单次 PATCH 原子保存资料和执行终端', async () => {
  const source = await readFile(viewPath, 'utf8')
  const saveBlock = source.match(/async function saveAccount\(\)[\s\S]*?async function deleteAccount/)?.[0] ?? ''

  assert.match(saveBlock, /method: 'PATCH'/)
  assert.match(saveBlock, /executor_id: form\.value\.executor_id \|\| null/)
  assert.doesNotMatch(saveBlock, /\/executor/)
})

test('接口校验错误展示具体字段信息而不是 object Object', async () => {
  const source = await readFile(apiPath, 'utf8')

  assert.match(source, /formatApiError/)
  assert.match(source, /Array\.isArray\(detail\)/)
  assert.doesNotMatch(source, /new ApiRequestError\(payload\.detail \|\|/)
})
