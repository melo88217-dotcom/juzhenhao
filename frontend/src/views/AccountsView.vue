<script setup lang="ts">
import { Archive, Check, Pencil, Plus, RefreshCw, RotateCcw, Search, ShieldAlert, Trash2, X } from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'

import { apiFetch } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import type { Account, CollectionSchedule, Executor, ExecutorCommand, Platform } from '../types'
import { compactNumber, formatDate, platformMeta } from '../utils'

const accounts = ref<Account[]>([])
const executors = ref<Executor[]>([])
const collectionSchedule = ref<CollectionSchedule | null>(null)
const loading = ref(true)
const keyword = ref('')
const platform = ref<Platform | ''>('')
const groupName = ref('')
const accountScope = ref<'active' | 'archived'>('active')
const message = ref('')
const error = ref('')
const syncingCommands = ref<Record<string, string>>({})
const syncPollTimers = new Set<ReturnType<typeof setTimeout>>()
const showCreate = ref(false)
const editingAccount = ref<Account | null>(null)
const deletingAccount = ref<Account | null>(null)
const archivingAccount = ref<Account | null>(null)
const saving = ref(false)
const deleting = ref(false)
const archiving = ref(false)
const form = ref({ platform: 'douyin' as Platform, handle: '', display_name: '', group_name: '默认分组', project_name: '致雅品牌矩阵', owner_name: '', executor_id: '' })
const emptyForm = () => ({ platform: 'douyin' as Platform, handle: '', display_name: '', group_name: '默认分组', project_name: '致雅品牌矩阵', owner_name: '', executor_id: '' })
const scheduleLabel = computed(() => {
  if (!collectionSchedule.value?.enabled) return '自动同步已关闭'
  return `每日 ${collectionSchedule.value.times.join('、')} 自动同步`
})

const scopeLabel = (scope?: string) => ({ last_7_days: '近7日', lifetime: '累计' })[scope || ''] || ''

const groupOptions = computed(() => [...new Set(accounts.value.map(account => account.group_name).filter(Boolean))]
  .sort((left, right) => left.localeCompare(right, 'zh-CN')))

const filtered = computed(() => accounts.value.filter((account) => {
  const matchKeyword = !keyword.value || `${account.display_name}${account.handle}${account.owner_name}`.includes(keyword.value)
  const matchPlatform = !platform.value || account.platform === platform.value
  const matchGroup = !groupName.value || account.group_name === groupName.value
  return matchKeyword && matchPlatform && matchGroup
}))

async function load() {
  loading.value = true
  error.value = ''
  try {
    ;[accounts.value, executors.value, collectionSchedule.value] = await Promise.all([
      apiFetch<Account[]>(`/accounts?archived=${accountScope.value === 'archived'}`),
      apiFetch<Executor[]>('/executors'),
      apiFetch<CollectionSchedule>('/settings/collection-schedule'),
    ])
  }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '加载失败' }
  finally { loading.value = false }
}

async function sync(account: Account, fullPublished = false) {
  message.value = ''
  error.value = ''
  try {
    const suffix = fullPublished ? '?full_published=true' : ''
    const result = await apiFetch<{ command_id: string; status: string; reused: boolean }>(`/accounts/${account.id}/sync${suffix}`, { method: 'POST' })
    syncingCommands.value = { ...syncingCommands.value, [account.id]: result.command_id }
    message.value = result.reused
      ? `「${account.display_name}」已有${fullPublished ? '全量核对' : '补采'}任务正在执行，已继续跟踪进度`
      : `已将「${account.display_name}」加入${fullPublished ? '已发布作品全量核对' : '补采'}队列`
    void pollSync(account, result.command_id, 0, fullPublished)
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '同步请求失败' }
}

async function pollSync(account: Account, commandId: string, attempt = 0, fullPublished = false) {
  try {
    const command = await apiFetch<ExecutorCommand>(`/executors/commands/${commandId}`)
    if (['completed', 'partial', 'failed', 'cancelled'].includes(command.status)) {
      const next = { ...syncingCommands.value }
      delete next[account.id]
      syncingCommands.value = next
      await load()
      if (command.status === 'completed') message.value = `「${account.display_name}」${fullPublished ? '全量核对' : '补采'}完成，数据已刷新`
      else if (command.status === 'partial') message.value = `「${account.display_name}」补采部分成功：${command.requires_human_reason || '部分指标暂无数据'}`
      else error.value = `「${account.display_name}」补采失败：${command.error_message || command.requires_human_reason || '请到执行终端查看原因'}`
      return
    }
    if (attempt >= 120) {
      error.value = `「${account.display_name}」补采仍在执行，请稍后刷新查看`
      return
    }
    const timer = setTimeout(() => {
      syncPollTimers.delete(timer)
      void pollSync(account, commandId, attempt + 1, fullPublished)
    }, 2000)
    syncPollTimers.add(timer)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '查询补采进度失败'
  }
}

async function openLogin(account: Account) {
  message.value = ''
  try {
    const result = await apiFetch<{ command_id: string; stage: string }>(`/accounts/${account.id}/login`, { method: 'POST' })
    message.value = result.stage === 'queued'
      ? `登录任务已排队，等待「${account.executor_name}」领取`
      : `登录任务状态：${result.stage}`
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '登录窗口打开失败' }
}

async function confirmLogin(account: Account) {
  message.value = ''
  error.value = ''
  try {
    await apiFetch(`/accounts/${account.id}/confirm-login`, { method: 'POST' })
    message.value = `已确认「${account.display_name}」登录成功`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '登录确认失败' }
}

function openCreate() {
  editingAccount.value = null
  form.value = emptyForm()
  showCreate.value = true
}

function openEdit(account: Account) {
  showCreate.value = false
  editingAccount.value = account
  form.value = {
    platform: account.platform,
    handle: account.handle,
    display_name: account.display_name,
    group_name: account.group_name,
    project_name: account.project_name,
    owner_name: account.owner_name,
    executor_id: account.executor_id || '',
  }
}

function closeForm() {
  showCreate.value = false
  editingAccount.value = null
}

async function saveAccount() {
  error.value = ''
  message.value = ''
  saving.value = true
  try {
    if (editingAccount.value) {
      const { executor_id, ...profile } = form.value
      await apiFetch(`/accounts/${editingAccount.value.id}`, { method: 'PATCH', body: JSON.stringify(profile) })
      await apiFetch(`/accounts/${editingAccount.value.id}/executor`, { method: 'POST', body: JSON.stringify({ executor_id: executor_id || null }) })
      message.value = `已更新账号「${form.value.display_name}」`
    } else {
      await apiFetch('/accounts', { method: 'POST', body: JSON.stringify({ ...form.value, executor_id: form.value.executor_id || null, tags: [] }) })
      message.value = `已创建账号「${form.value.display_name}」`
    }
    closeForm()
    form.value = emptyForm()
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : editingAccount.value ? '更新失败' : '创建失败' }
  finally { saving.value = false }
}

async function deleteAccount() {
  if (!deletingAccount.value) return
  error.value = ''
  message.value = ''
  deleting.value = true
  const account = deletingAccount.value
  try {
    await apiFetch(`/accounts/${account.id}`, { method: 'DELETE' })
    deletingAccount.value = null
    message.value = `已删除账号「${account.display_name}」`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '删除失败' }
  finally { deleting.value = false }
}

async function archiveAccount() {
  if (!archivingAccount.value) return
  error.value = ''
  message.value = ''
  archiving.value = true
  const account = archivingAccount.value
  try {
    await apiFetch(`/accounts/${account.id}/archive`, { method: 'POST' })
    archivingAccount.value = null
    message.value = `已归档账号「${account.display_name}」`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '归档失败' }
  finally { archiving.value = false }
}

async function restoreAccount(account: Account) {
  error.value = ''
  message.value = ''
  try {
    await apiFetch(`/accounts/${account.id}/restore`, { method: 'POST' })
    message.value = `已恢复账号「${account.display_name}」`
    await load()
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '恢复失败' }
}

onMounted(load)
onUnmounted(() => {
  syncPollTimers.forEach(timer => clearTimeout(timer))
  syncPollTimers.clear()
})
watch(accountScope, () => {
  groupName.value = ''
  void load()
})
</script>

<template>
  <PageHeading title="账号管理" description="集中维护四个平台账号、负责人、登录状态与每日数据同步">
    <button class="button" @click="load"><RefreshCw :size="14" /> 刷新</button>
    <button class="button primary" @click="openCreate"><Plus :size="14" /> 添加账号</button>
  </PageHeading>
  <div v-if="message" class="success-banner">{{ message }}</div>
  <div v-if="error" class="error-banner">{{ error }}</div>
  <Panel title="矩阵账号" :subtitle="accountScope === 'active' ? `在用 ${accounts.length} 个账号，${accounts.filter(a => !a.login_valid).length} 个需要处理` : `已归档 ${accounts.length} 个账号，可恢复或彻底删除`" flush>
    <div class="toolbar account-toolbar">
      <div class="search-box"><Search :size="14" /><input v-model="keyword" class="input" placeholder="搜索账号、负责人" /></div>
      <select v-model="platform" class="select"><option value="">全部平台</option><option v-for="(meta, key) in platformMeta" :key="key" :value="key">{{ meta.name }}</option></select>
      <select v-model="groupName" class="select account-group"><option value="">全部分组</option><option v-for="group in groupOptions" :key="group" :value="group">{{ group }}</option></select>
      <select v-model="accountScope" class="select account-scope"><option value="active">在用账号</option><option value="archived">已归档账号</option></select>
      <div class="toolbar-spacer" /><span class="tag">{{ scheduleLabel }}</span>
    </div>
    <div v-if="loading" class="loading">正在加载账号</div>
    <div v-else class="table-wrap">
      <table class="data-table">
        <thead><tr><th>账号</th><th>分组 / 项目</th><th>负责人</th><th>执行终端</th><th>粉丝</th><th>播放</th><th>点赞 / 评论</th><th>健康状态</th><th>最后同步</th><th>操作</th></tr></thead>
        <tbody><tr v-for="account in filtered" :key="account.id">
          <td><div class="account-cell"><span class="avatar">{{ account.display_name.slice(0, 1) }}</span><div><span class="table-title">{{ account.display_name }}</span><span class="table-subtitle"><PlatformBadge :platform="account.platform" /> @{{ account.handle }}</span></div></div></td>
          <td><span class="table-title">{{ account.group_name }}</span><span class="table-subtitle">{{ account.project_name }}</span></td>
          <td>{{ account.owner_name || '未分配' }}</td>
          <td><span class="table-title">{{ account.executor_name || '未绑定' }}</span><span class="table-subtitle" :class="{ 'warning-text': account.executor_status !== 'online' }">{{ account.executor_status === 'online' ? '在线' : account.executor_status === 'offline' ? '离线' : '请选择终端' }}</span></td>
          <td>{{ compactNumber(account.latest_metrics?.followers) }}</td>
          <td><span class="table-title">{{ compactNumber(account.latest_metrics?.plays) }}</span><span v-if="scopeLabel(account.latest_metrics?.scopes?.plays)" class="table-subtitle">{{ scopeLabel(account.latest_metrics?.scopes?.plays) }}</span></td>
          <td>{{ compactNumber(account.latest_metrics?.likes) }} / {{ compactNumber(account.latest_metrics?.comments) }}</td>
          <td><span class="health-label" :class="account.health_status"><i />{{ account.health_status === 'healthy' ? '健康' : account.health_status === 'warning' ? '预警' : '离线' }}</span><span v-if="!account.login_valid" class="table-subtitle warning-text">登录尚未验证</span></td>
          <td>{{ formatDate(account.last_synced_at) }}</td>
          <td><div class="table-actions"><template v-if="!account.archived"><button class="button small" :disabled="Boolean(syncingCommands[account.id])" @click="sync(account)"><RefreshCw :size="12" /> {{ syncingCommands[account.id] ? '同步中' : '补采' }}</button><button v-if="account.platform === 'douyin'" class="button small" :disabled="Boolean(syncingCommands[account.id])" title="完整读取创作者中心已发布列表，并停止展示不在列表中的旧作品" @click="sync(account, true)"><RotateCcw :size="12" /> 全量核对</button><button v-if="!account.login_valid" class="button danger small" :disabled="account.executor_status !== 'online'" :title="account.executor_status === 'online' ? '打开登录窗口' : '请先绑定并启动执行终端'" @click="openLogin(account)"><ShieldAlert :size="12" /> 登录</button><button v-if="!account.login_valid" class="button primary small" @click="confirmLogin(account)"><Check :size="12" /> 确认已登录</button><button class="button small" title="修改账号" @click="openEdit(account)"><Pencil :size="12" /> 修改</button><button class="button small" title="归档账号" @click="archivingAccount = account"><Archive :size="12" /> 归档</button></template><button v-else class="button small" title="恢复账号" @click="restoreAccount(account)"><RotateCcw :size="12" /> 恢复</button><button class="button danger small" title="彻底删除账号" @click="deletingAccount = account"><Trash2 :size="12" /> 彻底删除</button></div></td>
        </tr></tbody>
      </table>
    </div>
  </Panel>

  <div v-if="showCreate || editingAccount" class="modal-backdrop" @click.self="closeForm">
    <section class="modal" role="dialog" aria-modal="true" :aria-labelledby="editingAccount ? 'edit-account-title' : 'create-account-title'">
      <header class="modal-header"><h2 :id="editingAccount ? 'edit-account-title' : 'create-account-title'">{{ editingAccount ? '修改矩阵账号' : '添加矩阵账号' }}</h2><button class="icon-button" aria-label="关闭" @click="closeForm"><X :size="18" /></button></header>
      <div class="modal-body form-grid">
        <div class="field"><label>平台</label><select v-model="form.platform" class="select"><option v-for="(meta, key) in platformMeta" :key="key" :value="key">{{ meta.name }}</option></select></div>
        <div class="field"><label>账号名称</label><input v-model="form.display_name" class="input" placeholder="例如：致雅空间美学" /></div>
        <div class="field"><label>平台账号标识</label><input v-model="form.handle" class="input" placeholder="平台用户名或唯一标识" /></div>
        <div class="field"><label>负责人</label><input v-model="form.owner_name" class="input" placeholder="运营负责人" /></div>
        <div class="field"><label>账号分组</label><input v-model="form.group_name" class="input" /></div>
        <div class="field"><label>所属项目</label><input v-model="form.project_name" class="input" /></div>
        <div class="field span-2"><label>执行终端</label><select v-model="form.executor_id" class="select"><option value="">暂不绑定</option><option v-for="node in executors" :key="node.id" :value="node.id">{{ node.name }} · {{ node.status === 'online' ? '在线' : '离线' }}</option></select><span class="field-help">登录、采集和发布会在绑定的运营电脑上打开 Chrome。</span></div>
        <p class="field-help span-2">创建后需在对应执行终端中打开独立浏览器环境，由运营人员扫码登录。系统不会保存平台密码。</p>
      </div>
      <footer class="modal-footer"><button class="button" :disabled="saving" @click="closeForm">取消</button><button class="button primary" :disabled="saving || !form.handle.trim() || !form.display_name.trim()" @click="saveAccount">{{ saving ? '保存中…' : editingAccount ? '保存修改' : '创建账号' }}</button></footer>
    </section>
  </div>

  <div v-if="archivingAccount" class="modal-backdrop" @click.self="!archiving && (archivingAccount = null)">
    <section class="modal confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="archive-account-title">
      <header class="modal-header"><h2 id="archive-account-title">归档账号</h2><button class="icon-button" aria-label="关闭" :disabled="archiving" @click="archivingAccount = null"><X :size="18" /></button></header>
      <div class="modal-body delete-confirmation"><span class="archive-icon"><Archive :size="20" /></span><div><strong>确定归档「{{ archivingAccount.display_name }}」？</strong><p>归档后账号将退出日常同步和发布选择，历史数据会完整保留，并且可以随时恢复。</p></div></div>
      <footer class="modal-footer"><button class="button" :disabled="archiving" @click="archivingAccount = null">取消</button><button class="button primary" :disabled="archiving" @click="archiveAccount">{{ archiving ? '归档中…' : '确认归档' }}</button></footer>
    </section>
  </div>

  <div v-if="deletingAccount" class="modal-backdrop" @click.self="!deleting && (deletingAccount = null)">
    <section class="modal confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="delete-account-title">
      <header class="modal-header"><h2 id="delete-account-title">彻底删除账号</h2><button class="icon-button" aria-label="关闭" :disabled="deleting" @click="deletingAccount = null"><X :size="18" /></button></header>
      <div class="modal-body delete-confirmation"><span class="delete-icon"><Trash2 :size="20" /></span><div><strong>确定彻底删除「{{ deletingAccount.display_name }}」？</strong><p>关联的执行记录、发布记录、历史指标和视频数据都会永久删除，此操作无法撤销。只想停用账号时，请选择归档。</p></div></div>
      <footer class="modal-footer"><button class="button" :disabled="deleting" @click="deletingAccount = null">取消</button><button class="button danger" :disabled="deleting" @click="deleteAccount">{{ deleting ? '删除中…' : '确认彻底删除' }}</button></footer>
    </section>
  </div>
</template>

<style scoped>
.account-toolbar { margin: 0; padding: 11px 13px; border-bottom: 1px solid var(--border); }.search-box { position: relative; }.search-box svg { position: absolute; z-index: 1; left: 10px; top: 11px; color: #60778c; }.search-box .input { padding-left: 31px; }.table-subtitle :deep(.platform-badge i) { width: 16px; height: 16px; border-radius: 4px; font-size: 7px; }.table-subtitle :deep(.platform-badge span) { display: none; }.health-label { display: flex; align-items: center; gap: 5px; font-size: 9px; }.health-label i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }.health-label.healthy { color: var(--success); }.health-label.warning { color: var(--warning); }.health-label.offline { color: var(--danger); }.warning-text { color: #d89432; }
.confirm-modal { width: min(480px, 100%); }.delete-confirmation { display: flex; align-items: flex-start; gap: 13px; }.delete-confirmation strong { color: #f4f8fc; font-size: 12px; }.delete-confirmation p { margin: 7px 0 0; color: var(--muted); font-size: 10px; line-height: 1.6; }.delete-icon { flex: 0 0 38px; height: 38px; display: grid; place-items: center; border-radius: 9px; color: var(--danger); background: rgba(255, 94, 104, .1); }
.archive-icon { flex: 0 0 38px; height: 38px; display: grid; place-items: center; border-radius: 9px; color: #69b7ff; background: rgba(37, 131, 239, .1); }.account-scope { width: 120px !important; }
</style>
