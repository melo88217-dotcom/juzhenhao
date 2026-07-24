import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const viewPath = new URL('../src/views/MatrixAssetsView.vue', import.meta.url)
const routerPath = new URL('../src/router.ts', import.meta.url)
const shellPath = new URL('../src/components/AppShell.vue', import.meta.url)

test('矩阵资产页面包含确认稿的总览结构和六个台账标签', async () => {
  const source = await readFile(viewPath, 'utf8')
  for (const label of ['资产总览', '达人档案', '手机号', '实名主体', '移动设备', '风险事项']) {
    assert.match(source, new RegExp(label))
  }
  for (const label of ['IP达人', '平台账号', '四平台覆盖率', '网页登录待核验', '在用手机号']) {
    assert.match(source, new RegExp(label))
  }
  assert.match(source, /class="overview-grid"/)
  assert.match(source, /class="asset-drawer"/)
})

test('矩阵资产页面接入真实接口而不是浏览器本地数据', async () => {
  const source = await readFile(viewPath, 'utf8')
  assert.match(source, /\/matrix-assets\/overview/)
  assert.match(source, /\/matrix-assets\/suggestions\/refresh/)
  assert.match(source, /\/matrix-assets\/import\/validate/)
  assert.match(source, /inspect-login/)
  assert.match(source, /login-observations/)
  assert.match(source, /method: 'PUT'/)
  assert.match(source, /\/matrix-assets\/accounts\/\$\{account\.id\}\/assets/)
  assert.match(source, /保存补全信息/)
  assert.match(source, /不影响保存补全信息/)
  assert.match(source, /account\.executor_status !== 'online'/)
  assert.doesNotMatch(source, /localStorage/)
})

test('矩阵资产路由与侧栏入口保持独立', async () => {
  const router = await readFile(routerPath, 'utf8')
  const shell = await readFile(shellPath, 'utf8')
  assert.match(router, /path: '\/matrix-assets'/)
  assert.match(shell, /path: '\/matrix-assets', label: '矩阵资产'/)
  assert.match(shell, /path: '\/accounts', label: '账号管理'/)
})
