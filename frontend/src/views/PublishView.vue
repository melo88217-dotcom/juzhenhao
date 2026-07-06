<script setup lang="ts">
import { Check, CircleAlert, Send, SlidersHorizontal } from '@lucide/vue'
import { onMounted, ref } from 'vue'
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

function toggleAccount(id: string) {
  selectedAccounts.value = selectedAccounts.value.includes(id)
    ? selectedAccounts.value.filter((item) => item !== id)
    : [...selectedAccounts.value, id]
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

      <Panel title="2. 选择发布账号" subtitle="同一平台可选择多个矩阵账号">
        <div class="account-picker">
          <button v-for="account in accounts" :key="account.id" :class="{ selected: selectedAccounts.includes(account.id) }" @click="toggleAccount(account.id)">
            <PlatformBadge :platform="account.platform" compact /><span><strong>{{ account.display_name }}</strong><small>{{ account.owner_name }} · {{ account.login_valid ? '登录有效' : '需重新登录' }}</small></span><i><Check :size="12" /></i>
          </button>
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
.publish-layout { display: grid; grid-template-columns: minmax(0, 1fr) 300px; gap: 11px; align-items: start; }.publish-main { display: grid; gap: 11px; }.publish-side { display: grid; gap: 11px; position: sticky; top: 0; }.account-picker { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 7px; }.account-picker button { min-width: 0; display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 8px; min-height: 50px; padding: 7px 9px; border: 1px solid var(--border); border-radius: 8px; color: #8ea2b5; text-align: left; background: rgba(8, 24, 38, .55); cursor: pointer; }.account-picker button.selected { border-color: #2f83ca; background: rgba(33, 117, 190, .13); }.account-picker button > span { min-width: 0; display: grid; gap: 4px; }.account-picker strong { overflow: hidden; color: #d3e0ea; font-size: 10px; white-space: nowrap; text-overflow: ellipsis; }.account-picker small { color: #60778b; font-size: 8px; }.account-picker button > i { width: 18px; height: 18px; display: grid; place-items: center; border: 1px solid #284861; border-radius: 50%; color: transparent; }.account-picker button.selected > i { color: white; border-color: var(--primary); background: var(--primary); }.override-tabs { display: flex; gap: 5px; padding-bottom: 10px; border-bottom: 1px solid var(--border); }.override-tabs button { height: 30px; display: flex; align-items: center; gap: 5px; padding: 0 9px; border: 1px solid transparent; border-radius: 6px; color: #72889b; background: transparent; font-size: 9px; cursor: pointer; }.override-tabs button.active { color: #dfeaf3; border-color: #2b5e84; background: #133957; }.override-tabs :deep(.platform-badge i) { width: 18px; height: 18px; border-radius: 4px; font-size: 7px; }.override-form { margin-top: 12px; }.check-list { display: grid; gap: 6px; }.check-list > div { display: grid; grid-template-columns: auto 1fr; align-items: center; gap: 8px; padding: 8px; border: 1px solid var(--border); border-radius: 7px; }.check-list i { width: 20px; height: 20px; display: grid; place-items: center; border-radius: 50%; color: #556b7e; background: #14283a; }.check-list .pass i { color: #072016; background: var(--success); }.check-list span { display: grid; gap: 3px; }.check-list strong { color: #c7d5e0; font-size: 9px; }.check-list small { color: #62788b; font-size: 8px; }.safety-note { display: flex; gap: 8px; margin: 12px 0; padding: 9px; border: 1px solid rgba(245,170,47,.2); border-radius: 7px; color: var(--warning); background: rgba(245,170,47,.06); }.safety-note p { display: grid; gap: 4px; margin: 0; }.safety-note strong { font-size: 9px; }.safety-note span { color: #917844; font-size: 8px; line-height: 1.5; }.submit-task { width: 100%; }.strategy { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; color: #6f879a; }.strategy span { padding: 4px 6px; border: 1px solid var(--border); border-radius: 5px; font-size: 8px; }
</style>
