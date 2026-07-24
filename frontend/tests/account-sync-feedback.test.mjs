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
