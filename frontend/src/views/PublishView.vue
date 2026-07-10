<script setup lang="ts">
import { Check, ChevronDown, CircleAlert, Minus, Search, Send, SlidersHorizontal } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { apiFetch } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import type { Account, Asset, Platform } from '../types'
import { fileSize, platformMeta } from '../utils'

const route = useRoute()
const router = useRouter()
const assets = ref<Asset[]>([])
const accounts = ref<Account[]>([])
const name = ref('')
const assetId = ref(String(route.query.asset || ''))
const selectedAccounts = ref<string[]>([])
const scheduledAt = ref('')
const overrides = ref<Record<string, { title: string; description: string; topics: string }>>({})
const activePlatform = ref<Platform>('douyin')
const submitting = ref(false)
const error = ref('')
const accountKeyword = ref('')
const expandedGroups = ref<string[]>([])

const accountGroups = computed(() => {
  const keyword = accountKeyword.value.trim().toLocaleLowerCase('zh-CN')
  const groups = new Map<string, Account[]>()
  for (const account of accounts.value) {
    const groupName = account.group_name || '未分组账号'
    const searchable = `${groupName} ${account.display_name} ${account.handle} ${account.owner_name}`.toLocaleLowerCase('zh-CN')
    if (keyword && !searchable.includes(keyword)) continue
    if (!groups.has(groupName)) groups.set(groupName, [])
    groups.get(groupName)!.push(account)
  }
  return [...groups.entries()]
    .map(([name, items]) => ({ name, accounts: items }))
    .sort((left, right) => left.name.localeCompare(right.name, 'zh-CN'))
})

const selectedGroupCount = computed(() => new Set(accounts.value
  .filter(account => selectedAccounts.value.includes(account.id))
  .map(account => account.group_name || '未分组账号')).size)

function toggleAccount(id: string) {
  selectedAccounts.value = selectedAccounts.value.includes(id)
    ? selectedAccounts.value.filter((item) => item !== id)
    : [...selectedAccounts.value, id]
}

function selectedInGroup(groupAccounts: Account[]) {
  return groupAccounts.filter(account => selectedAccounts.value.includes(account.id)).length
}

function toggleGroup(groupAccounts: Account[]) {
  const ids = groupAccounts.map(account => account.id)
  const allSelected = ids.every(id => selectedAccounts.value.includes(id))
  selectedAccounts.value = allSelected
    ? selectedAccounts.value.filter(id => !ids.includes(id))
    : [...new Set([...selectedAccounts.value, ...ids])]
}

function toggleExpanded(groupName: string) {
  expandedGroups.value = expandedGroups.value.includes(groupName)
    ? expandedGroups.value.filter(name => name !== groupName)
    : [...expandedGroups.value, groupName]
}

function ensureOverride(platform: Platform) {
  if (!overrides.value[platform]) overrides.value[platform] = { title: '', description: '', topics: '' }
  return overrides.value[platform]
}

async function submit() {
  submitting.value = true
  error.value = ''
  try {
    const platformOverrides = Object.fromEntries(Object.entries(overrides.value).map(([key, value]) => [key, { ...value, topics: value.topics.split(/[,，\s]+/).filter(Boolean) }]))
    const scheduledAtUtc = scheduledAt.value ? new Date(scheduledAt.value).toISOString() : null
    await apiFetch('/tasks', {
      method: 'POST',
      body: JSON.stringify({ name: name.value, asset_id: assetId.value, account_ids: selectedAccounts.value, scheduled_at: scheduledAtUtc, platform_overrides: platformOverrides }),
    })
    await router.push('/tasks')
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '创建失败' }
  finally { submitting.value = false }
}

onMounted(async () => {
  try {
    ;[assets.value, accounts.value] = await Promise.all([apiFetch<Asset[]>('/assets'), apiFetch<Account[]>('/accounts')])
    if (!assetId.value && assets.value.length) assetId.value = assets.value[0].id
    for (const platform of Object.keys(platformMeta) as Platform[]) ensureOverride(platform)
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '数据加载失败' }
})
</script>

<template>
  <PageHeading title="矩阵发布" description="统一素材、按平台覆盖文案，自动填写后由运营人员最终确认" />
  <div v-if="error" class="error-banner">{{ error }}</div>
  <div class="publish-layout">
    <div class="publish-main">
      <Panel title="1. 基础信息" subtitle="选择局域网素材并设置任务名称">
        <div class="form-grid">
          <div class="field"><label>任务名称</label><input v-model="name" class="input" placeholder="例如：6月案例合集矩阵发布" /></div>
          <div class="field"><label>发布时间</label><input v-model="scheduledAt" class="input" type="datetime-local" /><span class="field-help">留空表示立即进入执行队列</span></div>
          <div class="field span-2"><label>视频素材</label><select v-model="assetId" class="select"><option disabled value="">请选择素材</option><option v-for="asset in assets" :key="asset.id" :value="asset.id">{{ asset.title }} · {{ fileSize(asset.file_size) }}</option></select></div>
        </div>
      </Panel>

      <Panel title="2. 选择发布账号" subtitle="按账号管理中的矩阵分组选择，可整组发布或展开单独选择">
        <div class="account-toolbar">
          <label class="account-search"><Search :size="14" /><input v-model="accountKeyword" placeholder="搜索矩阵分组或账号" /></label>
          <span v-if="selectedAccounts.length">已选 {{ selectedGroupCount }} 个矩阵分组 · {{ selectedAccounts.length }} 个账号</span>
          <span v-else>共 {{ accountGroups.length }} 个矩阵分组 · {{ accounts.length }} 个账号</span>
        </div>
        <div class="matrix-groups">
          <section v-for="group in accountGroups" :key="group.name" class="matrix-group" :class="{ active: selectedInGroup(group.accounts) }">
            <div class="matrix-group-head">
              <button class="group-check" :class="{ selected: selectedInGroup(group.accounts) === group.accounts.length, partial: selectedInGroup(group.accounts) > 0 && selectedInGroup(group.accounts) < group.accounts.length }" :aria-label="`选择矩阵分组 ${group.name}`" @click="toggleGroup(group.accounts)">
                <Check v-if="selectedInGroup(group.accounts) === group.accounts.length" :size="13" />
                <Minus v-else-if="selectedInGroup(group.accounts) > 0" :size="13" />
              </button>
              <button class="group-summary" @click="toggleGroup(group.accounts)">
                <span><strong>{{ group.name }}</strong><small>{{ selectedInGroup(group.accounts) ? `已选 ${selectedInGroup(group.accounts)}/${group.accounts.length} 个账号` : `${group.accounts.length} 个账号` }}</small></span>
                <span class="group-platforms"><PlatformBadge v-for="account in group.accounts" :key="account.id" :platform="account.platform" compact /></span>
              </button>
              <button class="group-expand" :class="{ expanded: expandedGroups.includes(group.name) }" :aria-label="expandedGroups.includes(group.name) ? '收起分组' : '展开分组'" @click="toggleExpanded(group.name)"><ChevronDown :size="15" /></button>
            </div>
            <div v-if="expandedGroups.includes(group.name)" class="group-accounts">
              <button v-for="account in group.accounts" :key="account.id" :class="{ selected: selectedAccounts.includes(account.id) }" @click="toggleAccount(account.id)">
                <PlatformBadge :platform="account.platform" compact /><span><strong>{{ account.display_name }}</strong><small>@{{ account.handle }} · {{ account.login_valid ? '登录有效' : '需重新登录' }}</small></span><i><Check :size="12" /></i>
              </button>
            </div>
          </section>
          <div v-if="!accountGroups.length" class="account-empty">没有匹配的矩阵分组或账号</div>
        </div>
      </Panel>

      <Panel title="3. 平台内容覆盖" subtitle="未填写时使用素材库中的统一标题与文案">
        <div class="override-tabs"><button v-for="(meta, key) in platformMeta" :key="key" :class="{ active: activePlatform === key }" @click="activePlatform = key as Platform"><PlatformBadge :platform="key as Platform" compact />{{ meta.name }}</button></div>
        <div class="form-grid override-form">
          <div class="field span-2"><label>{{ platformMeta[activePlatform].name }}专属标题</label><input v-model="ensureOverride(activePlatform).title" class="input" placeholder="留空使用素材名称" /></div>
          <div class="field span-2"><label>专属简介</label><textarea v-model="ensureOverride(activePlatform).description" class="textarea" placeholder="留空使用统一文案" /></div>
          <div class="field span-2"><label>话题</label><input v-model="ensureOverride(activePlatform).topics" class="input" placeholder="用空格或逗号分隔，例如：装修 设计灵感 长春" /></div>
        </div>
      </Panel>
    </div>

    <aside class="publish-side">
      <Panel title="发布预检" subtitle="任务创建前的安全检查">
        <div class="check-list">
          <div :class="{ pass: assetId }"><i><Check :size="12" /></i><span><strong>视频素材</strong><small>{{ assetId ? '已选择局域网素材' : '尚未选择' }}</small></span></div>
          <div :class="{ pass: selectedAccounts.length }"><i><Check :size="12" /></i><span><strong>发布账号</strong><small>已选择 {{ selectedAccounts.length }} 个</small></span></div>
          <div :class="{ pass: name }"><i><Check :size="12" /></i><span><strong>任务信息</strong><small>{{ name ? '任务名称已填写' : '请填写任务名称' }}</small></span></div>
        </div>
        <div class="safety-note"><CircleAlert :size="15" /><p><strong>最终提交始终由人工完成</strong><span>验证码、登录失效或页面变化会暂停任务，不会盲目提交。</span></p></div>
        <button class="button primary submit-task" :disabled="submitting || !assetId || !name || !selectedAccounts.length" @click="submit"><Send :size="14" />{{ submitting ? '创建中…' : `创建 ${selectedAccounts.length} 个发布任务` }}</button>
      </Panel>
      <Panel title="执行策略" subtitle="稳健运行，不做风控绕过">
        <div class="strategy"><SlidersHorizontal :size="19" /><span>单账号串行</span><span>失败自动退避</span><span>异常立即转人工</span></div>
      </Panel>
    </aside>
  </div>
</template>

<style scoped>
.publish-layout { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 11px; align-items: start; }.publish-main { display: grid; gap: 11px; }.publish-side { display: grid; gap: 11px; position: sticky; top: 0; }.account-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 8px; }.account-toolbar > span { color: #70879a; font-size: 9px; white-space: nowrap; }.account-search { width: min(330px, 100%); height: 32px; display: flex; align-items: center; gap: 7px; padding: 0 10px; border: 1px solid var(--border); border-radius: 7px; color: #60798e; background: rgba(8, 24, 38, .55); }.account-search:focus-within { border-color: #2f83ca; }.account-search input { width: 100%; border: 0; outline: 0; color: #cbd9e4; background: transparent; font: inherit; font-size: 9px; }.matrix-groups { display: grid; gap: 7px; }.matrix-group { overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: rgba(8, 24, 38, .42); }.matrix-group.active { border-color: rgba(47, 131, 202, .65); background: rgba(33, 117, 190, .07); }.matrix-group-head { min-height: 54px; display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 8px; padding: 7px 9px; }.group-check { width: 20px; height: 20px; display: grid; place-items: center; padding: 0; border: 1px solid #31516a; border-radius: 5px; color: transparent; background: transparent; cursor: pointer; }.group-check.selected, .group-check.partial { color: white; border-color: var(--primary); background: var(--primary); }.group-summary { min-width: 0; display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 0; border: 0; color: inherit; text-align: left; background: transparent; cursor: pointer; }.group-summary > span:first-child { min-width: 0; display: grid; gap: 4px; }.group-summary strong { overflow: hidden; color: #d7e4ed; font-size: 11px; white-space: nowrap; text-overflow: ellipsis; }.group-summary small { color: #667f93; font-size: 8px; }.group-platforms { display: flex; align-items: center; gap: 4px; }.group-platforms :deep(.platform-badge span) { display: none; }.group-expand { width: 28px; height: 28px; display: grid; place-items: center; padding: 0; border: 0; border-radius: 5px; color: #6f899d; background: transparent; cursor: pointer; }.group-expand:hover { color: #c7d8e5; background: rgba(255,255,255,.04); }.group-expand svg { transition: transform .18s ease; }.group-expand.expanded svg { transform: rotate(180deg); }.group-accounts { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; padding: 8px; border-top: 1px solid var(--border); background: rgba(3, 15, 25, .25); }.group-accounts > button { min-width: 0; display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 8px; min-height: 48px; padding: 7px 9px; border: 1px solid var(--border); border-radius: 7px; color: #8ea2b5; text-align: left; background: rgba(8, 24, 38, .55); cursor: pointer; }.group-accounts > button.selected { border-color: #2f83ca; background: rgba(33, 117, 190, .13); }.group-accounts > button > span { min-width: 0; display: grid; gap: 4px; }.group-accounts strong { overflow: hidden; color: #d3e0ea; font-size: 10px; white-space: nowrap; text-overflow: ellipsis; }.group-accounts small { overflow: hidden; color: #60778b; font-size: 8px; white-space: nowrap; text-overflow: ellipsis; }.group-accounts > button > i { width: 18px; height: 18px; display: grid; place-items: center; border: 1px solid #284861; border-radius: 50%; color: transparent; }.group-accounts > button.selected > i { color: white; border-color: var(--primary); background: var(--primary); }.account-empty { padding: 22px; border: 1px dashed var(--border); border-radius: 8px; color: #637b8e; text-align: center; font-size: 9px; }.override-tabs { display: flex; gap: 5px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }.override-tabs button { height: 30px; display: flex; align-items: center; gap: 5px; padding: 0 9px; border: 1px solid transparent; border-radius: 6px; color: #72889b; background: transparent; font-size: 9px; cursor: pointer; }.override-tabs button.active { color: #dfeaf3; border-color: #2b5e84; background: #133957; }.override-tabs :deep(.platform-badge i) { width: 18px; height: 18px; border-radius: 4px; font-size: 7px; }.override-form { margin-top: 12px; }.check-list { display: grid; gap: 6px; }.check-list > div { display: grid; grid-template-columns: auto 1fr; align-items: center; gap: 8px; padding: 8px; border: 1px solid var(--border); border-radius: 7px; }.check-list i { width: 20px; height: 20px; display: grid; place-items: center; border-radius: 50%; color: #556b7e; background: #14283a; }.check-list .pass i { color: #072016; background: var(--success); }.check-list span { display: grid; gap: 3px; }.check-list strong { color: #c7d5e0; font-size: 9px; }.check-list small { color: #62788b; font-size: 8px; }.safety-note { display: flex; gap: 8px; margin: 12px 0; padding: 9px; border: 1px solid rgba(245,170,47,.2); border-radius: 7px; color: var(--warning); background: rgba(245,170,47,.06); }.safety-note p { display: grid; gap: 4px; margin: 0; }.safety-note strong { font-size: 9px; }.safety-note span { color: #917844; font-size: 8px; line-height: 1.5; }.submit-task { width: 100%; }.strategy { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; color: #6f879a; }.strategy span { padding: 4px 6px; border: 1px solid var(--border); border-radius: 5px; font-size: 8px; }
@media (max-width: 900px) { .publish-layout { grid-template-columns: 1fr; }.publish-side { position: static; }.account-toolbar { align-items: stretch; flex-direction: column; }.group-accounts { grid-template-columns: 1fr; } }
</style>
