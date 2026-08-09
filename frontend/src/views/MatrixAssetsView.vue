<script setup lang="ts">
import {
  AlertTriangle,
  Archive,
  Check,
  Eye,
  FileSpreadsheet,
  Fingerprint,
  Link2,
  MonitorSmartphone,
  PackageSearch,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Smartphone,
  UserRound,
  X,
} from '@lucide/vue'
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { apiFetch, authenticatedDownload, getStoredUser } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import type {
  ExecutorCommand,
  IdentityAsset,
  LoginObservation,
  MatrixAccount,
  MatrixLoginStatus,
  MatrixOverview,
  MatrixSuggestion,
  MobileDeviceAsset,
  PhoneAsset,
  Platform,
  TalentAsset,
  TalentMatrix,
} from '../types'
import { formatDate, platformMeta } from '../utils'

type TabKey = 'overview' | 'talents' | 'phones' | 'identities' | 'devices' | 'risks'
type FormKind = 'talent' | 'phone' | 'identity' | 'device'
type BindingDraft = { phone: string; identity: string }

const route = useRoute()
const router = useRouter()
const user = getStoredUser()
const canEdit = computed(() => ['super_admin', 'manager'].includes(user?.role || ''))
const canOperate = computed(() => ['super_admin', 'manager', 'operator'].includes(user?.role || ''))
const tabs: Array<{ key: TabKey; label: string }> = [
  { key: 'overview', label: '资产总览' },
  { key: 'talents', label: '达人档案' },
  { key: 'phones', label: '手机号' },
  { key: 'identities', label: '实名主体' },
  { key: 'devices', label: '移动设备' },
  { key: 'risks', label: '风险事项' },
]
const platforms: Platform[] = ['douyin', 'kuaishou', 'xiaohongshu', 'wechat_channels']
const activeTab = ref<TabKey>((route.query.tab as TabKey) || 'overview')
const overview = ref<MatrixOverview>({
  stats: { talents: 0, accounts: 0, coverage_rate: 0, login_pending: 0, active_phones: 0, active_devices: 0 },
  talents: [], unassigned_accounts: [], risks: [], pending_suggestions: 0,
})
const talents = ref<TalentAsset[]>([])
const phones = ref<PhoneAsset[]>([])
const identities = ref<IdentityAsset[]>([])
const devices = ref<MobileDeviceAsset[]>([])
const suggestions = ref<MatrixSuggestion[]>([])
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const message = ref('')
const keyword = ref('')
const filterPlatform = ref('')
const filterLogin = ref('')
const selectedTalent = ref<TalentMatrix | null>(null)
const observations = ref<Record<string, LoginObservation[]>>({})
const bindSelection = ref<Record<string, BindingDraft>>({})
const savingAccounts = ref<Record<string, boolean>>({})
const talentDeviceSelection = ref('')
const savingTalentDevice = ref(false)
const unassignedTalent = ref<Record<string, string>>({})
const formKind = ref<FormKind | null>(null)
const editingId = ref('')
const form = ref<Record<string, string>>({})
const importOpen = ref(false)
const importFile = ref<File | null>(null)
const importResult = ref<{ token: string | null; valid_rows: number; errors: Array<{ sheet: string; row: number; message: string }>; sheets: Record<string, number> } | null>(null)
const revealData = ref<{ title: string; fields: Record<string, string> } | null>(null)
const selectedTalentDevice = computed(() => (
  devices.value.find(item => item.id === talentDeviceSelection.value) || null
))

const headingAction = computed(() => ({
  overview: { label: '新增达人', kind: 'talent' as FormKind },
  talents: { label: '新增达人', kind: 'talent' as FormKind },
  phones: { label: '新增手机号', kind: 'phone' as FormKind },
  identities: { label: '新增实名', kind: 'identity' as FormKind },
  devices: { label: '新增设备', kind: 'device' as FormKind },
  risks: { label: '新增达人', kind: 'talent' as FormKind },
})[activeTab.value])

function showError(reason: unknown, fallback = '操作失败') {
  error.value = reason instanceof Error ? reason.message : fallback
  message.value = ''
}

async function loadAll() {
  loading.value = true
  error.value = ''
  try {
    ;[overview.value, talents.value, phones.value, identities.value, devices.value, suggestions.value] = await Promise.all([
      apiFetch<MatrixOverview>('/matrix-assets/overview'),
      apiFetch<TalentAsset[]>('/matrix-assets/talents'),
      apiFetch<PhoneAsset[]>('/matrix-assets/phones'),
      apiFetch<IdentityAsset[]>('/matrix-assets/identities'),
      apiFetch<MobileDeviceAsset[]>('/matrix-assets/devices'),
      apiFetch<MatrixSuggestion[]>('/matrix-assets/suggestions'),
    ])
    if (selectedTalent.value) {
      const refreshedTalent = overview.value.talents.find(item => item.id === selectedTalent.value?.id) || null
      selectedTalent.value = refreshedTalent
      talentDeviceSelection.value = refreshedTalent?.device?.id || ''
    }
  } catch (reason) { showError(reason, '矩阵资产加载失败') }
  finally { loading.value = false }
}

async function applyFilters() {
  loading.value = true
  const query = new URLSearchParams()
  if (keyword.value.trim()) query.set('keyword', keyword.value.trim())
  if (filterPlatform.value) query.set('platform', filterPlatform.value)
  if (filterLogin.value) query.set('login_status', filterLogin.value)
  try { overview.value = await apiFetch<MatrixOverview>(`/matrix-assets/overview?${query}`) }
  catch (reason) { showError(reason, '筛选失败') }
  finally { loading.value = false }
}

function changeTab(key: TabKey) {
  activeTab.value = key
  void router.replace({ query: key === 'overview' ? {} : { tab: key } })
}

function accountFor(talent: TalentMatrix, platform: Platform) {
  return talent.accounts.find(account => account.platform === platform)
}

function loginText(status: MatrixLoginStatus) {
  return ({ matched: '一致', mismatched: '不一致', pending: '待核验', unavailable: '未检测' })[status]
}

function loginTone(status: MatrixLoginStatus) {
  return status === 'matched' ? 'success' : status === 'mismatched' ? 'danger' : status === 'pending' ? 'warning' : 'muted'
}

function statusText(status: string) {
  return ({ active: '在用', expiring: '临期', suspended: '停机', repair: '维修', retired: '退役', archived: '已归档' } as Record<string, string>)[status] || status
}

function openCreate(kind: FormKind) {
  editingId.value = ''
  formKind.value = kind
  form.value = kind === 'talent'
    ? { code: '', name: '', aliases: '', owner_name: '', note: '' }
    : kind === 'phone'
      ? { label: '', number: '', carrier: '', plan_name: '', status: 'active', expires_at: '', note: '' }
      : kind === 'identity'
        ? { label: '', subject_type: 'personal', name: '', document_type: 'prc_id', document_number: '', company_name: '', legal_representative: '', status: 'active', note: '' }
        : { asset_code: '', brand: '', model: '', os_name: '', os_version: '', serial_number: '', imei: '', custodian: '', status: 'active', note: '' }
}

function openEdit(kind: FormKind, item: TalentAsset | PhoneAsset | IdentityAsset | MobileDeviceAsset) {
  formKind.value = kind
  editingId.value = item.id
  if (kind === 'talent') {
    const value = item as TalentAsset
    form.value = { code: value.code, name: value.name, aliases: value.aliases.join('、'), owner_name: value.owner_name, note: value.note }
  } else if (kind === 'phone') {
    const value = item as PhoneAsset
    form.value = { label: value.label, number: '', carrier: value.carrier, plan_name: value.plan_name, status: value.status, expires_at: value.expires_at || '', note: value.note }
  } else if (kind === 'identity') {
    const value = item as IdentityAsset
    form.value = { label: value.label, subject_type: value.subject_type, name: '', document_type: value.document_type, document_number: '', company_name: value.company_name, legal_representative: '', status: value.status, note: value.note }
  } else {
    const value = item as MobileDeviceAsset
    form.value = { asset_code: value.asset_code, brand: value.brand, model: value.model, os_name: value.os_name, os_version: value.os_version, serial_number: '', imei: '', custodian: value.custodian, status: value.status, note: value.note }
  }
}

async function saveForm() {
  if (!formKind.value) return
  saving.value = true
  error.value = ''
  try {
    const kind = formKind.value
    const body: Record<string, unknown> = { ...form.value }
    if (kind === 'talent') body.aliases = form.value.aliases.split(/[、,，]/).map(value => value.trim()).filter(Boolean)
    if (kind === 'phone' && !form.value.expires_at) body.expires_at = null
    if (editingId.value) {
      const sensitiveByKind: Record<FormKind, string[]> = {
        talent: [], phone: ['number'], identity: ['name', 'document_number', 'legal_representative'], device: ['serial_number', 'imei'],
      }
      for (const key of sensitiveByKind[kind]) if (!String(body[key] || '').trim()) delete body[key]
    }
    const paths = { talent: 'talents', phone: 'phones', identity: 'identities', device: 'devices' }
    await apiFetch(`/matrix-assets/${paths[kind]}${editingId.value ? `/${editingId.value}` : ''}`, {
      method: editingId.value ? 'PATCH' : 'POST', body: JSON.stringify(body),
    })
    message.value = editingId.value ? '资产信息已更新' : '资产已新增'
    formKind.value = null
    await loadAll()
  } catch (reason) { showError(reason) }
  finally { saving.value = false }
}

async function archive(kind: FormKind, id: string, label: string) {
  if (!window.confirm(`确认归档“${label}”？历史关联会继续保留。`)) return
  const paths = { talent: 'talents', phone: 'phones', identity: 'identities', device: 'devices' }
  try {
    await apiFetch(`/matrix-assets/${paths[kind]}/${id}/archive`, { method: 'POST' })
    message.value = '资产已归档'
    await loadAll()
  } catch (reason) { showError(reason, '归档失败') }
}

async function reveal(kind: 'phone' | 'identity' | 'device', id: string, title: string) {
  try {
    const data = await apiFetch<{ fields: Record<string, string> }>(`/matrix-assets/reveal/${kind}/${id}`, { method: 'POST' })
    revealData.value = { title, fields: data.fields }
  } catch (reason) { showError(reason, '敏感信息读取失败') }
}

async function openTalent(talent: TalentMatrix | undefined) {
  if (!talent) return
  selectedTalent.value = talent
  talentDeviceSelection.value = talent.device?.id || ''
  const next: Record<string, BindingDraft> = {}
  talent.accounts.forEach((account) => {
    next[account.id] = {
      phone: account.phone?.id || '',
      identity: account.identity?.id || '',
    }
  })
  bindSelection.value = next
  const entries = await Promise.all(talent.accounts.map(async account => [account.id, await apiFetch<LoginObservation[]>(`/matrix-assets/accounts/${account.id}/login-observations`)] as const))
  observations.value = Object.fromEntries(entries)
}

function hasBindingChanges(account: MatrixAccount) {
  const draft = bindSelection.value[account.id]
  if (!draft) return false
  return draft.phone !== (account.phone?.id || '')
    || draft.identity !== (account.identity?.id || '')
}

function isBindingComplete(account: MatrixAccount) {
  const draft = bindSelection.value[account.id]
  return Boolean(draft?.phone && draft.identity)
}

async function saveAssetCompletion(account: MatrixAccount) {
  const draft = bindSelection.value[account.id]
  if (!draft || !hasBindingChanges(account)) return
  savingAccounts.value[account.id] = true
  error.value = ''
  try {
    await apiFetch(`/matrix-assets/accounts/${account.id}/assets`, {
      method: 'PUT',
      body: JSON.stringify({
        phone_id: draft.phone || null,
        identity_id: draft.identity || null,
      }),
    })
    message.value = `${account.display_name}的手机号和实名信息已保存`
    const talentId = selectedTalent.value?.id
    await loadAll()
    if (talentId) await openTalent(overview.value.talents.find(item => item.id === talentId))
  } catch (reason) { showError(reason, '补全信息保存失败') }
  finally { savingAccounts.value[account.id] = false }
}

function hasTalentDeviceChanges() {
  return talentDeviceSelection.value !== (selectedTalent.value?.device?.id || '')
}

async function saveTalentDevice() {
  if (!selectedTalent.value || !hasTalentDeviceChanges()) return
  savingTalentDevice.value = true
  error.value = ''
  const talentId = selectedTalent.value.id
  try {
    await apiFetch(`/matrix-assets/talents/${talentId}/device`, {
      method: 'PUT',
      body: JSON.stringify({ device_id: talentDeviceSelection.value || null }),
    })
    message.value = talentDeviceSelection.value
      ? `${selectedTalent.value.name}的当前登录设备已保存`
      : `${selectedTalent.value.name}的当前登录设备已解除`
    await loadAll()
    await openTalent(overview.value.talents.find(item => item.id === talentId))
  } catch (reason) { showError(reason, 'IP登录设备保存失败') }
  finally { savingTalentDevice.value = false }
}

async function assignUnassigned(account: MatrixAccount) {
  const talentId = unassignedTalent.value[account.id]
  if (!talentId) return
  try {
    await apiFetch(`/matrix-assets/accounts/${account.id}/talent/${talentId}`, { method: 'POST' })
    message.value = '账号已归属达人'
    await loadAll()
  } catch (reason) { showError(reason, '账号归属失败') }
}

async function pollCommand(accountId: string, commandId: string, attempt = 0) {
  if (attempt > 40) return
  const command = await apiFetch<ExecutorCommand>(`/executors/commands/${commandId}`)
  if (['completed', 'partial', 'failed', 'cancelled'].includes(command.status)) {
    await loadAll()
    if (selectedTalent.value) await openTalent(selectedTalent.value)
    message.value = command.status === 'completed' ? '网页登录身份核验完成' : command.requires_human_reason || command.error_message || '核验已结束'
    return
  }
  window.setTimeout(() => void pollCommand(accountId, commandId, attempt + 1), 1500)
}

async function inspectLogin(account: MatrixAccount) {
  if (account.executor_status !== 'online') {
    error.value = ''
    message.value = '执行终端当前离线；补全信息仍可正常保存，终端启动后再核验网页登录身份'
    return
  }
  try {
    const result = await apiFetch<{ command_id: string }>(`/matrix-assets/accounts/${account.id}/inspect-login`, { method: 'POST' })
    message.value = '网页登录身份核验已加入执行队列'
    void pollCommand(account.id, result.command_id)
  } catch (reason) { showError(reason, '无法发起网页登录核验') }
}

async function reviewLogin(account: MatrixAccount, decision: 'confirmed_match' | 'confirmed_mismatch') {
  const observation = observations.value[account.id]?.[0]
  if (!observation) return
  try {
    await apiFetch(`/matrix-assets/login-observations/${observation.id}/review`, { method: 'POST', body: JSON.stringify({ decision }) })
    message.value = '网页登录身份结果已确认'
    await loadAll()
    if (selectedTalent.value) await openTalent(selectedTalent.value)
  } catch (reason) { showError(reason, '确认失败') }
}

async function refreshSuggestions() {
  try {
    suggestions.value = await apiFetch<MatrixSuggestion[]>('/matrix-assets/suggestions/refresh', { method: 'POST' })
    message.value = `已生成 ${suggestions.value.length} 条待确认建议`
    await loadAll()
  } catch (reason) { showError(reason, '智能匹配失败') }
}

async function handleSuggestion(item: MatrixSuggestion, action: 'confirm' | 'reject') {
  try {
    await apiFetch(`/matrix-assets/suggestions/${item.id}/${action}`, { method: 'POST', body: action === 'confirm' ? JSON.stringify({ talent_id: item.talent_id }) : undefined })
    message.value = action === 'confirm' ? '匹配建议已确认' : '匹配建议已拒绝'
    await loadAll()
  } catch (reason) { showError(reason, '处理匹配建议失败') }
}

async function validateImport() {
  if (!importFile.value) return
  const body = new FormData()
  body.append('file', importFile.value)
  saving.value = true
  try { importResult.value = await apiFetch('/matrix-assets/import/validate', { method: 'POST', body }) }
  catch (reason) { showError(reason, '导入预检失败') }
  finally { saving.value = false }
}

async function commitImport() {
  if (!importResult.value?.token) return
  saving.value = true
  try {
    await apiFetch(`/matrix-assets/import/${importResult.value.token}/commit`, { method: 'POST' })
    importOpen.value = false
    importResult.value = null
    importFile.value = null
    message.value = 'Excel 资产已全部导入'
    await loadAll()
  } catch (reason) { showError(reason, '导入提交失败') }
  finally { saving.value = false }
}

watch(() => route.query.tab, value => { activeTab.value = (value as TabKey) || 'overview' })
onMounted(loadAll)
</script>

<template>
  <PageHeading title="矩阵资产管理中心" description="统一管理达人、平台账号、手机号、实名主体、移动设备与网页登录核验">
    <button class="button" @click="loadAll"><RefreshCw :size="14" /> 刷新</button>
    <button v-if="canEdit" class="button" @click="importOpen = true"><FileSpreadsheet :size="14" /> 导入资产</button>
    <button v-if="canEdit" class="button primary" @click="openCreate(headingAction.kind)"><Plus :size="14" /> {{ headingAction.label }}</button>
  </PageHeading>

  <div v-if="message" class="success-banner">{{ message }}</div>
  <div v-if="error" class="error-banner">{{ error }}</div>

  <section class="matrix-stats">
    <article><span class="stat-icon blue"><UserRound :size="20" /></span><div><small>IP达人</small><strong>{{ overview.stats.talents }}</strong><em>已建档达人</em></div></article>
    <article><span class="stat-icon green"><Link2 :size="20" /></span><div><small>平台账号</small><strong>{{ overview.stats.accounts }}</strong><em>四平台在用账号</em></div></article>
    <article><span class="stat-icon cyan"><PackageSearch :size="20" /></span><div><small>四平台覆盖率</small><strong>{{ overview.stats.coverage_rate }}%</strong><em>已确认账号归属</em></div></article>
    <article><span class="stat-icon amber"><ShieldCheck :size="20" /></span><div><small>网页登录待核验</small><strong>{{ overview.stats.login_pending }}</strong><em>含身份不一致</em></div></article>
    <article><span class="stat-icon green"><Smartphone :size="20" /></span><div><small>在用手机号</small><strong>{{ overview.stats.active_phones }}</strong><em>未归档号码</em></div></article>
    <article><span class="stat-icon violet"><MonitorSmartphone :size="20" /></span><div><small>移动设备</small><strong>{{ overview.stats.active_devices }}</strong><em>当前在用设备</em></div></article>
  </section>

  <nav class="matrix-tabs" aria-label="矩阵资产分类">
    <button v-for="tab in tabs" :key="tab.key" :class="{ active: activeTab === tab.key }" @click="changeTab(tab.key)">{{ tab.label }}<b v-if="tab.key === 'risks' && overview.risks.length">{{ overview.risks.length }}</b></button>
  </nav>

  <div v-if="loading" class="loading">正在加载矩阵资产</div>

  <template v-else-if="activeTab === 'overview'">
    <div class="matrix-toolbar">
      <div class="matrix-search"><Search :size="14" /><input v-model="keyword" class="input" placeholder="搜索达人、IP名称或账号" @keyup.enter="applyFilters" /></div>
      <select v-model="filterPlatform" class="select"><option value="">全部平台</option><option v-for="platform in platforms" :key="platform" :value="platform">{{ platformMeta[platform].name }}</option></select>
      <select v-model="filterLogin" class="select"><option value="">全部网页登录</option><option value="matched">一致</option><option value="pending">待核验</option><option value="mismatched">不一致</option><option value="unavailable">未检测</option></select>
      <button class="button small" @click="applyFilters">筛选</button>
    </div>
    <div class="overview-grid">
      <Panel title="达人矩阵" :subtitle="`共 ${overview.talents.length} 位达人，点击一行查看完整资产关系`" flush>
        <div v-if="!overview.talents.length" class="empty-state"><PackageSearch :size="28" /><strong>还没有达人资产</strong><span>新增达人后，可把现有四平台账号归属到达人。</span></div>
        <div v-else class="table-wrap matrix-table-wrap">
          <table class="data-table matrix-table">
            <thead><tr><th>达人/IP</th><th v-for="platform in platforms" :key="platform">{{ platformMeta[platform].name }}</th><th>手机号</th><th>实名</th><th>设备</th><th>网页登录</th><th>操作</th></tr></thead>
            <tbody><tr v-for="talent in overview.talents" :key="talent.id" @click="openTalent(talent)">
              <td><div class="talent-cell"><span class="avatar">{{ talent.name.slice(0, 1) }}</span><div><span class="table-title">{{ talent.name }}</span><span class="table-subtitle">{{ talent.code }}</span></div></div></td>
              <td v-for="platform in platforms" :key="platform">
                <div v-if="accountFor(talent, platform)" class="platform-account"><PlatformBadge :platform="platform" /><div><span>{{ accountFor(talent, platform)?.display_name }}</span><small>● 已归属</small></div></div>
                <span v-else class="missing-cell">— 未开通</span>
              </td>
              <td><span :class="talent.phone_count ? 'table-title' : 'warning-text'">{{ talent.accounts.find(a => a.phone)?.phone?.masked_number || '待补充' }}</span></td>
              <td><span :class="talent.identity_count ? 'table-title' : 'warning-text'">{{ talent.accounts.find(a => a.identity)?.identity?.masked_name || '待补充' }}</span><span v-if="talent.identity_count" class="table-subtitle success-text">已实名</span></td>
              <td><div v-if="talent.device" class="matrix-device-cell"><span class="table-title">{{ talent.device.asset_code }}</span><span class="table-subtitle">{{ talent.device.brand }} {{ talent.device.model }}</span></div><span v-else class="warning-text">未指定设备</span></td>
              <td><span class="login-badge" :class="`tone-${loginTone(talent.login_status)}`"><i />{{ loginText(talent.login_status) }}</span></td>
              <td><button class="button small" @click.stop="openTalent(talent)">查看</button></td>
            </tr></tbody>
          </table>
        </div>
      </Panel>

      <Panel title="风险与待办" :subtitle="`${overview.risks.length} 项需要关注`" flush>
        <div class="risk-list">
          <button v-for="risk in overview.risks.slice(0, 7)" :key="risk.id" class="risk-card" @click="risk.talent_id && openTalent(overview.talents.find(item => item.id === risk.talent_id)!)">
            <span :class="risk.tone"><AlertTriangle :size="17" /></span><div><strong>{{ risk.title }}</strong><small>{{ risk.detail }}</small></div><b>›</b>
          </button>
          <div v-if="!overview.risks.length" class="risk-empty"><ShieldCheck :size="25" /><span>当前没有风险事项</span></div>
          <button class="risk-all" @click="changeTab('risks')">查看全部风险 ›</button>
        </div>
      </Panel>
    </div>

    <Panel v-if="overview.unassigned_accounts.length" class="unassigned-panel" title="未归属账号" :subtitle="`${overview.unassigned_accounts.length} 个现有账号尚未关联达人`" flush>
      <table class="data-table"><thead><tr><th>账号</th><th>平台</th><th>登录状态</th><th>归属达人</th><th>操作</th></tr></thead><tbody>
        <tr v-for="account in overview.unassigned_accounts" :key="account.id"><td><span class="table-title">{{ account.display_name }}</span><span class="table-subtitle">@{{ account.handle }}</span></td><td><PlatformBadge :platform="account.platform" /></td><td>{{ account.login_valid ? '登录有效' : '需要登录' }}</td><td><select v-model="unassignedTalent[account.id]" class="select compact-select"><option value="">选择达人</option><option v-for="talent in talents" :key="talent.id" :value="talent.id">{{ talent.code }} · {{ talent.name }}</option></select></td><td><button class="button primary small" :disabled="!canEdit || !unassignedTalent[account.id]" @click="assignUnassigned(account)">确认归属</button></td></tr>
      </tbody></table>
    </Panel>
  </template>

  <Panel v-else-if="activeTab === 'talents'" title="达人档案" :subtitle="`在用 ${talents.length} 位达人`" flush>
    <div v-if="!talents.length" class="empty-state"><UserRound :size="28" /><strong>暂无达人档案</strong></div>
    <table v-else class="data-table"><thead><tr><th>达人编号</th><th>达人名称</th><th>别名</th><th>负责人</th><th>账号覆盖</th><th>更新时间</th><th>操作</th></tr></thead><tbody>
      <tr v-for="item in talents" :key="item.id"><td class="table-title">{{ item.code }}</td><td>{{ item.name }}</td><td>{{ item.aliases.join('、') || '—' }}</td><td>{{ item.owner_name }}</td><td>{{ overview.talents.find(value => value.id === item.id)?.platform_count || 0 }} / 4</td><td>{{ formatDate(item.updated_at) }}</td><td><div class="table-actions"><button class="button small" @click="openTalent(overview.talents.find(value => value.id === item.id)!)">查看</button><button v-if="canEdit" class="button small" @click="openEdit('talent', item)"><Pencil :size="12" /> 编辑</button><button v-if="canEdit" class="button danger small" @click="archive('talent', item.id, item.name)"><Archive :size="12" /> 归档</button></div></td></tr>
    </tbody></table>
  </Panel>

  <Panel v-else-if="activeTab === 'phones'" title="手机号台账" :subtitle="`在用 ${phones.filter(item => item.status === 'active').length} 个号码`" flush>
    <div v-if="!phones.length" class="empty-state"><Smartphone :size="28" /><strong>暂无手机号资产</strong></div>
    <table v-else class="data-table"><thead><tr><th>标签</th><th>手机号</th><th>运营商 / 套餐</th><th>状态</th><th>到期日</th><th>绑定账号</th><th>操作</th></tr></thead><tbody>
      <tr v-for="item in phones" :key="item.id"><td class="table-title">{{ item.label || `尾号 ${item.last_four}` }}</td><td>{{ item.masked_number }}</td><td>{{ item.carrier || '—' }}<span class="table-subtitle">{{ item.plan_name || '未填写套餐' }}</span></td><td><span class="status-badge" :class="item.status === 'active' ? 'tone-success' : 'tone-warning'"><i />{{ statusText(item.status) }}</span></td><td>{{ item.expires_at || '—' }}</td><td>{{ item.account_count }}</td><td><div class="table-actions"><button v-if="canEdit" class="button small" @click="reveal('phone', item.id, item.label || '手机号')"><Eye :size="12" /> 查看完整</button><button v-if="canEdit" class="button small" @click="openEdit('phone', item)"><Pencil :size="12" /> 编辑</button><button v-if="canEdit" class="button danger small" @click="archive('phone', item.id, item.label || item.masked_number)"><Archive :size="12" /> 归档</button></div></td></tr>
    </tbody></table>
  </Panel>

  <Panel v-else-if="activeTab === 'identities'" title="实名主体台账" :subtitle="`在用 ${identities.length} 个实名主体`" flush>
    <div v-if="!identities.length" class="empty-state"><Fingerprint :size="28" /><strong>暂无实名主体</strong></div>
    <table v-else class="data-table"><thead><tr><th>标签</th><th>主体</th><th>证件</th><th>企业名称</th><th>状态</th><th>绑定账号</th><th>操作</th></tr></thead><tbody>
      <tr v-for="item in identities" :key="item.id"><td class="table-title">{{ item.label || item.masked_name }}</td><td>{{ item.masked_name }}<span class="table-subtitle">{{ item.subject_type === 'company' ? '企业主体' : '个人主体' }}</span></td><td>{{ item.masked_document_number }}<span class="table-subtitle">{{ item.document_type }}</span></td><td>{{ item.company_name || '—' }}</td><td><span class="status-badge tone-success"><i />{{ statusText(item.status) }}</span></td><td>{{ item.account_count }}</td><td><div class="table-actions"><button v-if="canEdit" class="button small" @click="reveal('identity', item.id, item.label || '实名主体')"><Eye :size="12" /> 查看完整</button><button v-if="canEdit" class="button small" @click="openEdit('identity', item)"><Pencil :size="12" /> 编辑</button><button v-if="canEdit" class="button danger small" @click="archive('identity', item.id, item.label || item.masked_name)"><Archive :size="12" /> 归档</button></div></td></tr>
    </tbody></table>
  </Panel>

  <Panel v-else-if="activeTab === 'devices'" title="移动设备台账" :subtitle="`在用 ${devices.filter(item => item.status === 'active').length} 台设备`" flush>
    <div v-if="!devices.length" class="empty-state"><MonitorSmartphone :size="28" /><strong>暂无移动设备</strong></div>
    <table v-else class="data-table"><thead><tr><th>资产编号</th><th>设备</th><th>系统</th><th>序列号 / IMEI</th><th>保管人</th><th>承载IP</th><th>状态</th><th>操作</th></tr></thead><tbody>
      <tr v-for="item in devices" :key="item.id"><td class="table-title">{{ item.asset_code }}</td><td>{{ item.brand }} {{ item.model }}</td><td>{{ item.os_name }} {{ item.os_version }}</td><td>{{ item.masked_serial }}<span class="table-subtitle">IMEI {{ item.masked_imei }}</span></td><td>{{ item.custodian || '未分配' }}</td><td><span class="device-capacity">{{ item.active_talent_count }} 个IP</span></td><td><span class="status-badge" :class="item.status === 'active' ? 'tone-success' : 'tone-warning'"><i />{{ statusText(item.status) }}</span></td><td><div class="table-actions"><button v-if="canEdit" class="button small" @click="reveal('device', item.id, item.asset_code)"><Eye :size="12" /> 查看完整</button><button v-if="canEdit" class="button small" @click="openEdit('device', item)"><Pencil :size="12" /> 编辑</button><button v-if="canEdit" class="button danger small" @click="archive('device', item.id, item.asset_code)"><Archive :size="12" /> 归档</button></div></td></tr>
    </tbody></table>
  </Panel>

  <template v-else-if="activeTab === 'risks'">
    <div class="risk-page-grid">
      <Panel title="风险事项" :subtitle="`共 ${overview.risks.length} 项`" flush><div class="risk-table-list"><article v-for="risk in overview.risks" :key="risk.id"><span :class="risk.tone"><AlertTriangle :size="17" /></span><div><strong>{{ risk.title }}</strong><small>{{ risk.detail }}</small></div><button v-if="risk.talent_id" class="button small" @click="openTalent(overview.talents.find(item => item.id === risk.talent_id)!)">处理</button></article><div v-if="!overview.risks.length" class="empty-state"><ShieldCheck :size="28" /><strong>暂无风险事项</strong></div></div></Panel>
      <Panel title="智能匹配建议" :subtitle="`${suggestions.length} 条待确认`" flush><template #actions><button v-if="canEdit" class="button small" @click="refreshSuggestions"><RefreshCw :size="12" /> 重新匹配</button></template><div class="suggestion-list"><article v-for="item in suggestions" :key="item.id"><div><strong>{{ item.account_name }} → {{ item.talent_name }}</strong><small>{{ platformMeta[item.platform].name }} · 匹配度 {{ item.score }}% · {{ item.reasons.join('、') }}</small></div><div class="table-actions"><button class="button primary small" :disabled="!canEdit" @click="handleSuggestion(item, 'confirm')"><Check :size="12" /> 确认</button><button class="button small" :disabled="!canEdit" @click="handleSuggestion(item, 'reject')"><X :size="12" /> 拒绝</button></div></article><div v-if="!suggestions.length" class="empty-state"><Link2 :size="28" /><strong>暂无待确认建议</strong><button v-if="canEdit" class="button" @click="refreshSuggestions">扫描未归属账号</button></div></div></Panel>
    </div>
  </template>

  <div v-if="selectedTalent" class="drawer-backdrop" @click.self="selectedTalent = null">
    <aside class="asset-drawer">
      <header><div class="talent-cell"><span class="avatar large">{{ selectedTalent.name.slice(0, 1) }}</span><div><h2>{{ selectedTalent.name }}</h2><p>{{ selectedTalent.code }} · {{ selectedTalent.owner_name }}</p></div></div><button class="icon-button" aria-label="关闭" @click="selectedTalent = null"><X :size="18" /></button></header>
      <section class="drawer-summary"><div><small>平台账号</small><strong>{{ selectedTalent.platform_count }} / 4</strong></div><div><small>手机号</small><strong>{{ selectedTalent.phone_count }}</strong></div><div><small>实名主体</small><strong>{{ selectedTalent.identity_count }}</strong></div><div><small>当前设备</small><strong class="device-summary-code">{{ selectedTalent.device?.asset_code || '未绑定' }}</strong></div></section>
      <div class="drawer-body">
        <section class="talent-device-section">
          <header><div><strong>IP 当前登录设备</strong><span>一个IP只绑定一台设备；同一设备可以承载多个IP</span></div><span class="relation-badge">IP → 1台设备</span></header>
          <div class="talent-device-control">
            <select v-model="talentDeviceSelection" class="select">
              <option value="">暂不指定登录设备</option>
              <option v-for="item in devices" :key="item.id" :value="item.id">{{ item.asset_code }} · {{ item.brand }} {{ item.model }}</option>
            </select>
            <button v-if="canEdit" class="button primary" :disabled="savingTalentDevice || !hasTalentDeviceChanges()" @click="saveTalentDevice"><Check :size="14" /> {{ savingTalentDevice ? '保存中…' : hasTalentDeviceChanges() ? '保存设备绑定' : '设备已保存' }}</button>
          </div>
          <div v-if="selectedTalentDevice" class="current-device-card"><MonitorSmartphone :size="20" /><div><strong>{{ selectedTalentDevice.asset_code }}</strong><span>{{ selectedTalentDevice.brand }} {{ selectedTalentDevice.model }} · 保管人：{{ selectedTalentDevice.custodian || '未分配' }}</span></div><b>当前登录位置</b></div>
          <div v-else class="current-device-empty"><AlertTriangle :size="15" /><span>尚未指定该IP当前在哪台设备上登录</span></div>
        </section>
        <article v-for="account in selectedTalent.accounts" :key="account.id" class="account-asset-card">
          <div class="account-card-head"><div><PlatformBadge :platform="account.platform" /><strong>{{ account.display_name }}</strong><small>@{{ account.handle }}</small></div><span class="login-badge" :class="`tone-${loginTone(account.login_status)}`"><i />{{ loginText(account.login_status) }}</span></div>
          <section class="binding-section">
            <header><strong>补全账号资料</strong><span>手机号和实名按平台账号分别维护</span></header>
            <div class="binding-grid">
              <label><span>绑定手机号</span><div><select v-model="bindSelection[account.id].phone" class="select"><option value="">暂不绑定手机号</option><option v-for="item in phones" :key="item.id" :value="item.id">{{ item.masked_number }} · {{ item.label }}</option></select></div></label>
              <label><span>绑定实名</span><div><select v-model="bindSelection[account.id].identity" class="select"><option value="">暂不绑定实名主体</option><option v-for="item in identities" :key="item.id" :value="item.id">{{ item.masked_name }} · 尾号{{ item.document_last_four }}</option></select></div></label>
            </div>
            <footer class="completion-actions">
              <div><strong>{{ hasBindingChanges(account) ? '账号资料尚未保存' : isBindingComplete(account) ? '账号资料已保存' : '仍有资料待补全' }}</strong><small>资料保存不需要执行终端在线</small></div>
              <button v-if="canEdit" class="button primary completion-save" :disabled="savingAccounts[account.id] || !hasBindingChanges(account)" @click="saveAssetCompletion(account)"><Check :size="14" /> {{ savingAccounts[account.id] ? '保存中…' : hasBindingChanges(account) ? '保存账号资料' : isBindingComplete(account) ? '资料已保存' : '请选择后保存' }}</button>
            </footer>
          </section>
          <section class="login-verification">
            <header><strong>网页登录身份核验</strong><span>仅检查运营电脑浏览器当前登录的是不是这个账号</span></header>
            <div class="observed-login"><span>网页当前账号</span><strong>{{ account.observed_display_name || '尚未读取' }}</strong><small>{{ account.observed_handle ? `@${account.observed_handle}` : '' }} {{ account.observed_at ? `· ${formatDate(account.observed_at)}` : '' }}</small><button v-if="canOperate" class="button small" :disabled="account.executor_status !== 'online'" :title="account.executor_status === 'online' ? '读取运营电脑浏览器当前登录身份' : '执行终端离线不影响保存补全信息'" @click="inspectLogin(account)"><RefreshCw :size="12" /> 核验网页登录身份</button></div>
            <p class="executor-note" :class="account.executor_status"><MonitorSmartphone :size="13" /><span v-if="account.executor_status === 'online'">{{ account.executor_name || '执行终端' }}在线，可以进行网页身份核验</span><span v-else-if="account.executor_status === 'offline'">{{ account.executor_name || '绑定的执行终端' }}当前离线；不影响保存补全信息，终端启动后再核验</span><span v-else>账号尚未绑定执行终端；不影响保存补全信息</span></p>
          </section>
          <div v-if="observations[account.id]?.[0]?.review_status === 'pending'" class="review-actions"><span>系统判断：{{ observations[account.id][0].auto_status === 'matched' ? '可能一致' : observations[account.id][0].auto_status === 'mismatched' ? '可能不一致' : '无法判断' }}</span><button v-if="canEdit" class="button primary small" @click="reviewLogin(account, 'confirmed_match')">确认一致</button><button v-if="canEdit" class="button danger small" @click="reviewLogin(account, 'confirmed_mismatch')">确认不一致</button></div>
        </article>
        <div v-if="!selectedTalent.accounts.length" class="empty-state"><Link2 :size="28" /><strong>该达人还没有关联平台账号</strong><span>请从总览页“未归属账号”区域完成归属。</span></div>
      </div>
    </aside>
  </div>

  <div v-if="formKind" class="modal-backdrop">
    <section class="modal asset-form-modal" role="dialog" aria-modal="true">
      <header class="modal-header"><h2>{{ editingId ? '编辑' : '新增' }}{{ ({ talent: '达人档案', phone: '手机号', identity: '实名主体', device: '移动设备' })[formKind] }}</h2><button class="icon-button" @click="formKind = null"><X :size="18" /></button></header>
      <div class="modal-body form-grid">
        <template v-if="formKind === 'talent'"><div class="field"><label>达人编号</label><input v-model="form.code" class="input" placeholder="例如 IP-001" /></div><div class="field"><label>达人名称</label><input v-model="form.name" class="input" /></div><div class="field span-2"><label>别名</label><input v-model="form.aliases" class="input" placeholder="多个别名用顿号分隔" /></div><div class="field"><label>负责人</label><input v-model="form.owner_name" class="input" /></div><div class="field span-2"><label>备注</label><textarea v-model="form.note" class="textarea" /></div></template>
        <template v-else-if="formKind === 'phone'"><div class="field"><label>标签</label><input v-model="form.label" class="input" placeholder="例如 装修老韩主号" /></div><div class="field"><label>手机号</label><input v-model="form.number" class="input" :placeholder="editingId ? '留空表示不修改' : '请输入完整号码'" /></div><div class="field"><label>运营商</label><input v-model="form.carrier" class="input" /></div><div class="field"><label>套餐</label><input v-model="form.plan_name" class="input" /></div><div class="field"><label>状态</label><select v-model="form.status" class="select"><option value="active">在用</option><option value="expiring">临期</option><option value="suspended">停机</option></select></div><div class="field"><label>到期日</label><input v-model="form.expires_at" class="input" type="date" /></div><div class="field span-2"><label>备注</label><textarea v-model="form.note" class="textarea" /></div></template>
        <template v-else-if="formKind === 'identity'"><div class="field"><label>标签</label><input v-model="form.label" class="input" /></div><div class="field"><label>主体类型</label><select v-model="form.subject_type" class="select"><option value="personal">个人</option><option value="company">企业</option></select></div><div class="field"><label>实名姓名</label><input v-model="form.name" class="input" :placeholder="editingId ? '留空表示不修改' : ''" /></div><div class="field"><label>证件类型</label><select v-model="form.document_type" class="select"><option value="prc_id">身份证</option><option value="passport">护照</option><option value="business_license">营业执照</option><option value="other">其他</option></select></div><div class="field span-2"><label>证件号码</label><input v-model="form.document_number" class="input" :placeholder="editingId ? '留空表示不修改' : ''" /></div><div class="field"><label>企业名称</label><input v-model="form.company_name" class="input" /></div><div class="field"><label>法人</label><input v-model="form.legal_representative" class="input" :placeholder="editingId ? '留空表示不修改' : ''" /></div><div class="field span-2"><label>备注</label><textarea v-model="form.note" class="textarea" /></div></template>
        <template v-else><div class="field"><label>资产编号</label><input v-model="form.asset_code" class="input" placeholder="例如 MOB-001" /></div><div class="field"><label>保管人</label><input v-model="form.custodian" class="input" /></div><div class="field"><label>品牌</label><input v-model="form.brand" class="input" /></div><div class="field"><label>型号</label><input v-model="form.model" class="input" /></div><div class="field"><label>系统</label><input v-model="form.os_name" class="input" placeholder="iOS / Android" /></div><div class="field"><label>系统版本</label><input v-model="form.os_version" class="input" /></div><div class="field"><label>序列号</label><input v-model="form.serial_number" class="input" :placeholder="editingId ? '留空表示不修改' : ''" /></div><div class="field"><label>IMEI</label><input v-model="form.imei" class="input" :placeholder="editingId ? '留空表示不修改' : ''" /></div><div class="field"><label>状态</label><select v-model="form.status" class="select"><option value="active">在用</option><option value="repair">维修</option><option value="retired">退役</option></select></div><div class="field span-2"><label>备注</label><textarea v-model="form.note" class="textarea" /></div></template>
        <p v-if="formKind !== 'talent'" class="field-help span-2">完整敏感信息会加密保存，普通列表和非管理角色始终只显示脱敏值。</p>
      </div>
      <footer class="modal-footer"><button class="button" :disabled="saving" @click="formKind = null">取消</button><button class="button primary" :disabled="saving" @click="saveForm">{{ saving ? '保存中…' : '保存' }}</button></footer>
    </section>
  </div>

  <div v-if="importOpen" class="modal-backdrop">
    <section class="modal import-modal"><header class="modal-header"><h2>批量导入矩阵资产</h2><button class="icon-button" @click="importOpen = false"><X :size="18" /></button></header><div class="modal-body import-body"><div class="import-guide"><FileSpreadsheet :size="30" /><div><strong>使用标准 Excel 模板</strong><p>先下载模板，填写达人、手机号、实名主体、设备及账号关联。系统预检通过后才会一次性写入。</p></div><button class="button" @click="authenticatedDownload('/matrix-assets/import-template', 'matrix-assets-import.xlsx')">下载模板</button></div><label class="file-drop"><input type="file" accept=".xlsx" @change="importFile = ($event.target as HTMLInputElement).files?.[0] || null" /><span>{{ importFile?.name || '选择填写后的 .xlsx 文件' }}</span></label><button class="button primary" :disabled="!importFile || saving" @click="validateImport">{{ saving ? '预检中…' : '开始预检' }}</button><div v-if="importResult" class="import-result"><strong>可导入 {{ importResult.valid_rows }} 行</strong><p v-if="!importResult.errors.length" class="success-text">全部校验通过，可以确认导入。</p><ul v-else><li v-for="(item, index) in importResult.errors" :key="index">{{ item.sheet }} 第 {{ item.row }} 行：{{ item.message }}</li></ul></div></div><footer class="modal-footer"><button class="button" @click="importOpen = false">取消</button><button class="button primary" :disabled="!importResult?.token || saving" @click="commitImport">确认导入</button></footer></section>
  </div>

  <div v-if="revealData" class="modal-backdrop" @click.self="revealData = null"><section class="modal reveal-modal"><header class="modal-header"><h2>{{ revealData.title }} · 完整信息</h2><button class="icon-button" @click="revealData = null"><X :size="18" /></button></header><div class="modal-body"><div v-for="(value, key) in revealData.fields" :key="key" class="reveal-row"><span>{{ ({ number: '手机号', name: '姓名', document_number: '证件号码', legal_representative: '法人', serial_number: '序列号', imei: 'IMEI' } as Record<string, string>)[key] || key }}</span><strong>{{ value || '未填写' }}</strong></div><p class="field-help">此次查看已经记录到系统审计日志。</p></div></section></div>
</template>

<style scoped>
.matrix-stats { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 10px; margin-bottom: 14px; }
.matrix-stats article { min-width: 0; min-height: 92px; display: flex; align-items: center; gap: 12px; padding: 14px; border: 1px solid var(--border); border-radius: 10px; background: linear-gradient(145deg, rgba(15,36,57,.97), rgba(8,25,42,.97)); box-shadow: inset 0 1px rgba(255,255,255,.02); }
.matrix-stats article > div { min-width: 0; display: grid; gap: 3px; }.matrix-stats small { color: #9db0c1; font-size: 10px; }.matrix-stats strong { color: white; font-size: 22px; line-height: 1.1; }.matrix-stats em { overflow: hidden; color: #61778b; font-size: 9px; font-style: normal; white-space: nowrap; text-overflow: ellipsis; }
.stat-icon { width: 42px; height: 42px; flex: 0 0 42px; display: grid; place-items: center; border-radius: 9px; }.stat-icon.blue { color: #4aa0ff; background: rgba(37,131,239,.14); }.stat-icon.green { color: #39dd91; background: rgba(39,217,139,.12); }.stat-icon.cyan { color: #43cce8; background: rgba(56,203,232,.12); }.stat-icon.amber { color: #f7ad38; background: rgba(245,170,47,.13); }.stat-icon.violet { color: #a78bfa; background: rgba(139,92,246,.13); }
.matrix-tabs { height: 48px; display: flex; align-items: stretch; gap: 28px; margin-bottom: 14px; border-bottom: 1px solid var(--border); }.matrix-tabs button { position: relative; display: flex; align-items: center; gap: 7px; padding: 0 3px; border: 0; color: #8498ab; background: transparent; font-size: 11px; cursor: pointer; }.matrix-tabs button.active { color: #44a3ff; font-weight: 700; }.matrix-tabs button.active::after { content: ''; position: absolute; right: 0; bottom: -1px; left: 0; height: 2px; background: #3195f8; }.matrix-tabs b { min-width: 17px; height: 17px; display: grid; place-items: center; border-radius: 9px; color: white; background: #b9434c; font-size: 8px; }
.matrix-toolbar { display: flex; gap: 8px; margin-bottom: 10px; }.matrix-toolbar .select { width: 150px; }.matrix-search { position: relative; width: 260px; }.matrix-search svg { position: absolute; z-index: 1; top: 11px; left: 10px; color: #60778c; }.matrix-search .input { padding-left: 31px; }
.overview-grid { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 12px; }.matrix-table-wrap { max-height: 480px; }.matrix-table { min-width: 1100px; }.matrix-table tbody tr { cursor: pointer; }.matrix-table td { height: 64px; padding: 8px 10px; }.talent-cell { display: flex; align-items: center; gap: 9px; }.avatar.large { width: 40px; height: 40px; font-size: 14px; }.platform-account { display: flex; align-items: center; gap: 7px; }.platform-account :deep(.platform-badge span) { display: none; }.platform-account :deep(.platform-badge i) { width: 22px; height: 22px; }.platform-account div { display: grid; gap: 3px; }.platform-account span { max-width: 95px; overflow: hidden; color: #d4e0ea; text-overflow: ellipsis; }.platform-account small { color: var(--success); font-size: 8px; }.missing-cell, .muted-text { color: #50677b; }.warning-text { color: var(--warning); }.success-text { color: var(--success) !important; }
.matrix-device-cell { display: grid; gap: 4px; min-width: 112px; }.matrix-device-cell .table-title { color: #69b6ff; font-size: 11px; font-weight: 800; }.matrix-device-cell .table-subtitle { max-width: 130px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }.device-capacity { color: #70b8ff; font-weight: 700; }
.login-badge { display: inline-flex; align-items: center; gap: 5px; font-size: 9px; font-weight: 700; }.login-badge i { width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.risk-list { padding: 8px 10px 10px; }.risk-card { width: 100%; min-height: 58px; display: flex; align-items: center; gap: 10px; padding: 9px; border: 1px solid rgba(44,78,105,.8); border-radius: 8px; color: inherit; background: rgba(10,29,46,.72); text-align: left; cursor: pointer; }.risk-card + .risk-card { margin-top: 8px; }.risk-card > span { width: 32px; height: 32px; flex: 0 0 32px; display: grid; place-items: center; border-radius: 50%; }.risk-card > span.danger { color: #ff7180; background: rgba(255,94,104,.13); }.risk-card > span.warning { color: var(--warning); background: rgba(245,170,47,.12); }.risk-card > span.info { color: #4caaff; background: rgba(37,131,239,.12); }.risk-card div { min-width: 0; flex: 1; display: grid; gap: 4px; }.risk-card strong { color: #edf4fb; font-size: 10px; }.risk-card small { overflow: hidden; color: #758a9d; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }.risk-card b { color: #668098; font-size: 17px; }.risk-all { width: 100%; height: 38px; margin-top: 8px; border: 0; border-top: 1px solid var(--border-soft); color: #3d9df8; background: transparent; font-size: 10px; cursor: pointer; }.risk-empty { min-height: 190px; display: grid; place-content: center; justify-items: center; gap: 8px; color: #61778b; font-size: 10px; }
.unassigned-panel { margin-top: 12px; }.compact-select { width: 230px; }
.risk-page-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }.risk-table-list, .suggestion-list { padding: 8px 12px; }.risk-table-list article, .suggestion-list article { min-height: 62px; display: flex; align-items: center; gap: 11px; padding: 10px 4px; border-bottom: 1px solid var(--border-soft); }.risk-table-list article > span { width: 32px; height: 32px; display: grid; place-items: center; border-radius: 8px; }.risk-table-list article > span.danger { color: var(--danger); background: rgba(255,94,104,.12); }.risk-table-list article > span.warning { color: var(--warning); background: rgba(245,170,47,.12); }.risk-table-list article > span.info { color: #4caaff; background: rgba(37,131,239,.12); }.risk-table-list article div, .suggestion-list article > div:first-child { min-width: 0; flex: 1; display: grid; gap: 5px; }.risk-table-list strong, .suggestion-list strong { color: #edf4fb; font-size: 11px; }.risk-table-list small, .suggestion-list small { color: #71869a; font-size: 9px; }
.drawer-backdrop { position: fixed; z-index: 45; inset: 0; display: flex; justify-content: flex-end; background: rgba(1,7,12,.58); backdrop-filter: blur(2px); }.asset-drawer { width: min(760px, 72vw); height: 100%; display: grid; grid-template-rows: 70px auto minmax(0,1fr); border-left: 1px solid #28506f; background: #081724; box-shadow: -24px 0 70px rgba(0,0,0,.42); }.asset-drawer > header { display: flex; align-items: center; justify-content: space-between; padding: 0 18px; border-bottom: 1px solid var(--border); }.asset-drawer h2 { margin: 0; font-size: 16px; }.asset-drawer header p { margin: 4px 0 0; color: var(--muted); font-size: 9px; }.drawer-summary { display: grid; grid-template-columns: repeat(4,1fr); gap: 8px; padding: 12px 18px; border-bottom: 1px solid var(--border); }.drawer-summary div { min-width: 0; display: grid; gap: 4px; padding: 10px; border: 1px solid var(--border-soft); border-radius: 8px; background: rgba(17,39,61,.65); }.drawer-summary small { color: #71879b; font-size: 9px; }.drawer-summary strong { font-size: 16px; }.drawer-summary .device-summary-code { overflow: hidden; color: #75baff; font-size: 12px; text-overflow: ellipsis; white-space: nowrap; }.drawer-body { overflow: auto; padding: 14px 18px 24px; }.talent-device-section { padding: 14px; border: 1px solid rgba(69,158,244,.42); border-radius: 10px; background: linear-gradient(145deg, rgba(18,57,87,.88), rgba(9,31,49,.92)); }.talent-device-section > header { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; margin-bottom: 12px; }.talent-device-section > header > div { display: grid; gap: 5px; }.talent-device-section > header strong { color: #edf6fd; font-size: 12px; }.talent-device-section > header span { color: #7f96aa; font-size: 9px; }.talent-device-section .relation-badge { flex: 0 0 auto; padding: 5px 8px; border: 1px solid rgba(66,165,255,.35); border-radius: 12px; color: #68b6ff; background: rgba(35,131,222,.12); font-weight: 700; }.talent-device-control { display: grid; grid-template-columns: minmax(0,1fr) auto; gap: 8px; }.current-device-card { display: flex; align-items: center; gap: 10px; margin-top: 11px; padding: 10px; border: 1px solid rgba(47,216,139,.22); border-radius: 8px; color: #43d895; background: rgba(32,177,112,.07); }.current-device-card > div { min-width: 0; flex: 1; display: grid; gap: 4px; }.current-device-card strong { color: #eff8ff; font-size: 11px; }.current-device-card span { overflow: hidden; color: #7f96a9; font-size: 9px; text-overflow: ellipsis; white-space: nowrap; }.current-device-card b { color: #55dda0; font-size: 9px; }.current-device-empty { display: flex; align-items: center; gap: 7px; margin-top: 10px; color: var(--warning); font-size: 9px; }.account-asset-card { padding: 14px; border: 1px solid var(--border); border-radius: 10px; background: linear-gradient(145deg, #0d2236, #091b2c); }.talent-device-section + .account-asset-card, .account-asset-card + .account-asset-card { margin-top: 10px; }.account-card-head { display: flex; align-items: center; justify-content: space-between; padding-bottom: 10px; border-bottom: 1px solid var(--border-soft); }.account-card-head > div { display: flex; align-items: center; gap: 8px; }.account-card-head strong { font-size: 11px; }.account-card-head small { color: #6d8295; font-size: 9px; }.observed-login { display: grid; grid-template-columns: 90px minmax(100px,1fr) minmax(120px,1fr) auto; align-items: center; gap: 8px; padding: 11px 0; color: #73899d; font-size: 9px; }.observed-login strong { color: #dce7f0; font-size: 10px; }.review-actions { display: flex; align-items: center; justify-content: flex-end; gap: 7px; margin: -3px 0 10px; padding: 8px; border-radius: 7px; background: rgba(245,170,47,.06); }.review-actions span { margin-right: auto; color: var(--warning); font-size: 9px; }.binding-grid { display: grid; gap: 10px; }.binding-grid label { display: grid; grid-template-columns: 90px minmax(0,1fr); align-items: center; gap: 8px; color: #7f94a7; font-size: 9px; }.binding-grid label > div { display: flex; align-items: center; gap: 6px; }.binding-grid .select { min-height: 32px; }
.binding-section { margin-top: 12px; padding: 12px; border: 1px solid rgba(49,149,248,.25); border-radius: 9px; background: rgba(18,51,79,.32); }.binding-section > header, .login-verification > header { display: flex; align-items: baseline; gap: 9px; margin-bottom: 11px; }.binding-section > header strong, .login-verification > header strong { color: #e8f2fa; font-size: 11px; }.binding-section > header span, .login-verification > header span { color: #6e8498; font-size: 9px; }.binding-grid .select { width: 100%; }.device-picker { min-width: 0; }.device-picker .select { flex: 1; min-width: 0; }.completion-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 13px; padding-top: 11px; border-top: 1px solid var(--border-soft); }.completion-actions > div { display: grid; gap: 4px; }.completion-actions strong { color: #dce8f2; font-size: 10px; }.completion-actions small { color: #6c8295; font-size: 9px; }.completion-save { min-width: 132px; justify-content: center; }.login-verification { margin-top: 12px; padding: 12px; border: 1px solid var(--border-soft); border-radius: 9px; background: rgba(6,23,37,.5); }.login-verification .observed-login { padding: 0; }.executor-note { display: flex; align-items: center; gap: 6px; margin: 9px 0 0; padding-top: 9px; border-top: 1px solid var(--border-soft); color: #70879b; font-size: 9px; }.executor-note.online { color: var(--success); }.executor-note.offline { color: var(--warning); }.login-verification .button:disabled { cursor: not-allowed; opacity: .48; }
.asset-form-modal { width: min(680px, 100%); }.import-modal { width: min(720px, 100%); }.import-body { display: grid; gap: 14px; }.import-guide { display: flex; align-items: center; gap: 12px; padding: 14px; border: 1px solid var(--border); border-radius: 9px; background: #0c2235; }.import-guide > svg { color: #50a8fa; }.import-guide div { flex: 1; }.import-guide strong { font-size: 11px; }.import-guide p { margin: 5px 0 0; color: #71879b; font-size: 9px; line-height: 1.55; }.file-drop { min-height: 74px; display: grid; place-items: center; padding: 12px; border: 1px dashed #32658d; border-radius: 9px; color: #8fa4b6; background: rgba(27,75,111,.12); font-size: 10px; cursor: pointer; }.file-drop input { display: none; }.import-result { padding: 11px; border: 1px solid var(--border); border-radius: 8px; background: #081825; }.import-result strong { font-size: 11px; }.import-result p, .import-result li { color: #e78b91; font-size: 9px; }.import-result ul { max-height: 130px; overflow: auto; margin: 8px 0 0; padding-left: 18px; }.reveal-modal { width: min(480px,100%); }.reveal-row { display: grid; grid-template-columns: 110px 1fr; gap: 12px; padding: 11px 0; border-bottom: 1px solid var(--border-soft); }.reveal-row span { color: #73899d; font-size: 10px; }.reveal-row strong { color: #f4f8fc; font-size: 11px; word-break: break-all; }
@media (max-width: 1500px) { .matrix-stats { grid-template-columns: repeat(3,1fr); }.overview-grid { grid-template-columns: minmax(0,1fr) 280px; } }
</style>
