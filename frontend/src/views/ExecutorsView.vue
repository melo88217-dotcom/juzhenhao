<script setup lang="ts">
import { Check, Copy, MonitorCog, Plus, RefreshCw, RotateCcw, Trash2, X } from '@lucide/vue'
import { onMounted, onUnmounted, ref } from 'vue'

import { apiFetch, getStoredUser } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import type { Executor, ExecutorCommand } from '../types'
import { formatDate } from '../utils'

const executors = ref<Executor[]>([])
const commands = ref<ExecutorCommand[]>([])
const showCreate = ref(false)
const name = ref('')
const pairingCode = ref<{ code: string; expires_at: string } | null>(null)
const copied = ref(false)
const error = ref('')
const message = ref('')
const canManage = getStoredUser()?.role === 'super_admin'
let pollTimer: number | undefined

async function load() {
  try { ;[executors.value, commands.value] = await Promise.all([apiFetch<Executor[]>('/executors'), apiFetch<ExecutorCommand[]>('/executors/commands?limit=100')]) }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '加载失败' }
}
async function create() {
  try {
    pairingCode.value = await apiFetch<{ code: string; expires_at: string }>('/executors/pairing-codes', { method: 'POST', body: JSON.stringify({ name: name.value }) })
    showCreate.value = false; name.value = ''; copied.value = false
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '创建失败' }
}
async function copyToken() { if (!pairingCode.value) return; await navigator.clipboard.writeText(pairingCode.value.code); copied.value = true }
async function commandAction(command: ExecutorCommand, action: 'cancel' | 'retry') {
  error.value = ''; message.value = ''
  try {
    await apiFetch(`/executors/commands/${command.id}/${action}`, { method: 'POST' })
    message.value = action === 'cancel' ? '命令已取消' : '命令已重新排队'
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '操作失败' }
}
async function resetToken(node: Executor) {
  if (!window.confirm(`确定重置“${node.name}”的连接令牌吗？旧令牌会立即失效。`)) return
  try {
    const updated = await apiFetch<Executor & { token: string }>(`/executors/${node.id}/token/reset`, { method: 'POST' })
    await navigator.clipboard.writeText(`${updated.id}\n${updated.token}`); copied.value = true; message.value = '新凭证已复制，请立即更新对应运营电脑配置'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '重置失败' }
}
async function toggleExecutor(node: Executor) {
  try {
    await apiFetch(`/executors/${node.id}/${node.enabled ? 'disable' : 'enable'}`, { method: 'POST' })
    message.value = node.enabled ? '执行终端已停用' : '执行终端已启用'; await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '操作失败' }
}
function cancelableCommandCount(node: Executor) {
  return commands.value.filter(command => command.executor_id === node.id && ['queued', 'running', 'waiting_human'].includes(command.status)).length
}
async function cancelPendingCommands(node: Executor) {
  const count = cancelableCommandCount(node)
  if (!window.confirm(`确定取消“${node.name}”的 ${count} 条待处理命令吗？`)) return
  error.value = ''; message.value = ''
  try {
    const result = await apiFetch<{ cancelled_count: number }>(`/executors/${node.id}/commands/cancel-pending`, { method: 'POST' })
    message.value = `已取消 ${result.cancelled_count} 条待处理命令，现在可以移除终端`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '清理失败' }
}
async function removeExecutor(node: Executor) {
  const confirmed = window.confirm(
    `确定移除“${node.name}”吗？系统会自动解除该终端的账号绑定，并保留历史命令。此操作不可撤销。`,
  )
  if (!confirmed) return
  error.value = ''; message.value = ''
  try {
    await apiFetch(`/executors/${node.id}`, { method: 'DELETE' })
    message.value = `执行终端“${node.name}”已移除，原账号需要重新绑定终端`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '移除失败' }
}
const commandNames: Record<string, string> = { open_login: '打开登录', collect_interactions: '检查消息', collect_account: '历史账号采集', collect_video: '历史视频采集', prepare_publish: '准备发布' }
const statusNames: Record<string, string> = { queued: '已排队', running: '执行中', waiting_human: '等待人工', completed: '已完成', failed: '失败', cancelled: '已取消' }
onMounted(async () => { await load(); pollTimer = window.setInterval(load, 8000) })
onUnmounted(() => { if (pollTimer) window.clearInterval(pollTimer) })
</script>

<template>
  <PageHeading title="执行终端" description="运营电脑负责保管平台登录会话、打开创作者后台和自动填写内容">
    <button class="button" @click="load"><RefreshCw :size="14" /> 刷新</button>
    <button v-if="canManage" class="button primary" @click="showCreate = true"><Plus :size="14" /> 添加运营电脑</button>
  </PageHeading>
  <div v-if="error" class="error-banner">{{ error }}</div>
  <div v-if="message" class="success-banner">{{ message }}</div>
  <div v-if="pairingCode" class="token-banner"><div><strong>运营电脑配对码（10 分钟内有效，仅可使用一次）</strong><span>请在目标运营电脑的“致雅传媒桌面助手”中输入</span><code>{{ pairingCode.code }}</code></div><button class="button" @click="copyToken"><component :is="copied ? Check : Copy" :size="13" />{{ copied ? '已复制' : '复制配对码' }}</button></div>
  <section class="executor-grid">
    <Panel v-for="node in executors" :key="node.id">
      <article class="executor-card"><span class="executor-icon"><MonitorCog :size="25" /></span><div class="executor-title"><strong>{{ node.name }}</strong><small>{{ node.hostname || '尚未首次连接' }} · v{{ node.version }}</small></div><span class="executor-status" :class="node.enabled ? node.status : 'disabled'"><i />{{ !node.enabled ? '已停用' : node.status === 'online' ? '在线' : '离线' }}</span><dl><div><dt>最后心跳</dt><dd>{{ formatDate(node.last_heartbeat_at) }}</dd></div><div><dt>能力</dt><dd>{{ node.capabilities.length ? node.capabilities.join('、') : '等待上报' }}</dd></div></dl><div v-if="canManage" class="executor-actions"><button class="button small" @click="resetToken(node)">重置令牌</button><button class="button small" @click="toggleExecutor(node)">{{ node.enabled ? '停用' : '启用' }}</button><button v-if="!node.enabled && cancelableCommandCount(node)" class="button small" @click="cancelPendingCommands(node)">清理待处理（{{ cancelableCommandCount(node) }}）</button><button v-if="!node.enabled" class="button small danger" @click="removeExecutor(node)"><Trash2 :size="12" /> 移除</button></div></article>
    </Panel>
    <div v-if="!executors.length" class="empty-state"><MonitorCog :size="32" /><strong>还没有执行终端</strong><span>生成配对码后，在运营电脑安装桌面助手并输入配对码</span></div>
  </section>
  <Panel class="command-panel" title="执行命令" :subtitle="`共 ${commands.length} 条，${commands.filter(item => ['queued', 'running', 'waiting_human'].includes(item.status)).length} 条待处理`" flush>
    <div v-if="!commands.length" class="empty-state"><MonitorCog :size="28" /><strong>还没有执行命令</strong><span>绑定账号并发起登录、消息检查或发布后会显示在这里</span></div>
    <div v-else class="table-wrap"><table class="data-table"><thead><tr><th>任务</th><th>账号</th><th>执行终端</th><th>状态</th><th>说明</th><th>创建时间</th><th>操作</th></tr></thead><tbody><tr v-for="command in commands" :key="command.id"><td><span class="table-title">{{ commandNames[command.kind] || command.kind }}</span><span class="table-subtitle">{{ command.id.slice(0, 8) }}</span></td><td>{{ command.account_name || '—' }}</td><td>{{ command.executor_name || '未分配' }}</td><td><span class="command-status" :class="command.status"><i />{{ statusNames[command.status] || command.status }}</span></td><td class="command-reason">{{ command.error_message || command.requires_human_reason || '—' }}</td><td>{{ formatDate(command.created_at) }}</td><td><div class="table-actions"><button v-if="['queued', 'waiting_human'].includes(command.status)" class="button small" @click="commandAction(command, 'cancel')">取消</button><button v-if="['failed', 'cancelled'].includes(command.status)" class="button small" @click="commandAction(command, 'retry')"><RotateCcw :size="12" /> 重试</button></div></td></tr></tbody></table></div>
  </Panel>
  <Panel class="executor-help" title="执行端安全边界" subtitle="账号登录态不会上传到管理服务器"><div class="help-grid"><div><strong>独立浏览器环境</strong><span>每个账号使用独立 Chrome 用户目录，避免 Cookie 混用。</span></div><div><strong>人工最终确认</strong><span>自动化完成上传和填写，发布按钮始终由运营点击。</span></div><div><strong>异常立即暂停</strong><span>遇到验证码、登录失效、页面变化时回报原因并停止。</span></div></div></Panel>
  <div v-if="showCreate" class="modal-backdrop" @click.self="showCreate = false"><section class="modal"><header class="modal-header"><h2>添加运营电脑</h2><button class="icon-button" @click="showCreate = false"><X :size="18" /></button></header><div class="modal-body"><div class="field"><label>终端名称</label><input v-model="name" class="input" placeholder="例如：运营电脑-01" /><span class="field-help">系统将生成一个 10 分钟有效的一次性配对码。</span></div></div><footer class="modal-footer"><button class="button" @click="showCreate = false">取消</button><button class="button primary" :disabled="!name" @click="create">生成配对码</button></footer></section></div>
</template>

<style scoped>
.token-banner { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 10px; padding: 12px 14px; border: 1px solid rgba(245,170,47,.3); border-radius: 9px; background: rgba(245,170,47,.07); }.token-banner > div { min-width: 0; display: grid; gap: 5px; }.token-banner strong { color: #f7c36b; font-size: 11px; }.token-banner span { color: #8c794f; font-size: 8px; }.token-banner code { overflow: hidden; color: #dce5ed; font-size: 10px; white-space: nowrap; text-overflow: ellipsis; }.executor-grid { display: grid; grid-template-columns: repeat(3, minmax(0,1fr)); gap: 10px; }.executor-card { display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 10px; }.executor-icon { width: 45px; height: 45px; display: grid; place-items: center; border-radius: 9px; color: #4ba5ed; background: #143653; }.executor-title { display: grid; gap: 4px; }.executor-title strong { font-size: 11px; }.executor-title small { color: #62798d; font-size: 8px; }.executor-status { display: flex; align-items: center; gap: 5px; font-size: 9px; }.executor-status i, .command-status i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }.executor-status.online, .command-status.completed { color: var(--success); }.executor-status.offline, .executor-status.disabled, .command-status.cancelled { color: #718699; }.executor-card dl { grid-column: 1 / -1; display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 8px 0 0; padding-top: 10px; border-top: 1px solid var(--border); }.executor-card dl div { display: grid; gap: 3px; }.executor-card dt { color: #62788c; font-size: 8px; }.executor-card dd { margin: 0; color: #9bafc0; font-size: 9px; }.executor-actions { grid-column: 1 / -1; display: flex; justify-content: flex-end; gap: 6px; }.executor-help, .command-panel { margin-top: 10px; }.help-grid { display: grid; grid-template-columns: repeat(3,1fr); gap: 13px; }.help-grid div { display: grid; gap: 5px; padding: 10px; border-left: 2px solid #2c79b4; background: rgba(15, 43, 65, .45); }.help-grid strong { color: #c8d7e3; font-size: 10px; }.help-grid span { color: #657b8f; font-size: 9px; line-height: 1.6; }.command-status { display: flex; align-items: center; gap: 5px; color: #75a7d0; font-size: 9px; }.command-status.failed { color: var(--danger); }.command-status.waiting_human { color: var(--warning); }.command-reason { max-width: 260px; color: var(--muted); white-space: normal; line-height: 1.5; }
</style>
