<script setup lang="ts">
import { CheckCheck, ExternalLink, MessageCircle, MessagesSquare, RefreshCw } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'

import { apiFetch } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import type { Account, Interaction, InteractionType, Platform } from '../types'
import { formatDate } from '../utils'

const messages = ref<Interaction[]>([])
const accounts = ref<Account[]>([])
const platform = ref<Platform | ''>('')
const accountId = ref('')
const type = ref<InteractionType | ''>('')
const unreadOnly = ref(false)
const loading = ref(true)
const error = ref('')

const visible = computed(() => messages.value.filter(item =>
  (!platform.value || item.platform === platform.value)
  && (!accountId.value || item.account_id === accountId.value)
  && (!type.value || item.interaction_type === type.value)
  && (!unreadOnly.value || !item.is_read),
))

const labels: Record<InteractionType, string> = {
  direct_message: '新私信',
  comment: '新评论',
  comment_reply: '评论回复',
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    ;[messages.value, accounts.value] = await Promise.all([
      apiFetch<Interaction[]>('/interactions?limit=500'),
      apiFetch<Account[]>('/accounts'),
    ])
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '消息加载失败'
  } finally {
    loading.value = false
  }
}

async function markRead(item: Interaction) {
  if (item.is_read) return
  await apiFetch(`/interactions/${item.id}/read`, { method: 'POST' })
  item.is_read = true
}

async function markAllRead() {
  await apiFetch('/interactions/read-all', { method: 'POST' })
  messages.value.forEach(item => { item.is_read = true })
}

onMounted(load)
</script>

<template>
  <PageHeading title="消息中心" description="统一查看矩阵账号的新消息；小红书仅采集官方网页版私信，不采集评论。系统每1小时并加入0～5分钟随机延迟检查一次。">
    <button class="button" @click="load"><RefreshCw :size="13" /> 刷新</button>
    <button class="button primary" :disabled="!messages.some(item => !item.is_read)" @click="markAllRead"><CheckCheck :size="13" /> 全部已读</button>
  </PageHeading>
  <div v-if="error" class="error-banner">{{ error }}</div>
  <Panel title="全部消息" :subtitle="`${visible.length} 条消息，${messages.filter(item => !item.is_read).length} 条未读`" flush>
    <div class="toolbar interaction-toolbar">
      <select v-model="platform" class="select"><option value="">全部平台</option><option value="douyin">抖音</option><option value="wechat_channels">视频号</option><option value="xiaohongshu">小红书</option><option value="kuaishou">快手</option></select>
      <select v-model="accountId" class="select"><option value="">全部账号</option><option v-for="account in accounts" :key="account.id" :value="account.id">{{ account.display_name }}</option></select>
      <select v-model="type" class="select"><option value="">全部类型</option><option value="direct_message">新私信</option><option value="comment">新评论</option><option value="comment_reply">评论回复</option></select>
      <label class="unread-toggle"><input v-model="unreadOnly" type="checkbox" /> 只看未读</label>
    </div>
    <div v-if="loading" class="loading">正在读取消息</div>
    <div v-else-if="!visible.length" class="empty-state"><MessagesSquare :size="30" /><strong>暂无符合条件的消息</strong><span>执行终端完成首次检查后，新消息会显示在这里。</span></div>
    <div v-else class="interaction-list">
      <article v-for="item in visible" :key="item.id" :class="{ unread: !item.is_read }" @click="markRead(item)">
        <span class="interaction-icon"><MessageCircle :size="17" /></span>
        <div class="interaction-main">
          <div class="interaction-meta"><PlatformBadge v-if="item.platform" :platform="item.platform" /><strong>{{ item.account_name }}</strong><span class="interaction-kind">{{ labels[item.interaction_type] }}</span><time>{{ formatDate(item.occurred_at) }}</time></div>
          <div class="interaction-sender">{{ item.sender_name }}<i v-if="!item.is_read">未读</i></div>
          <p>{{ item.content || '（无文字内容）' }}</p>
          <small v-if="item.subject_title">关联内容：{{ item.subject_title }}</small>
        </div>
        <a v-if="item.platform_url" :href="item.platform_url" target="_blank" rel="noreferrer" class="button small" @click.stop><ExternalLink :size="12" /> 平台查看</a>
      </article>
    </div>
  </Panel>
</template>

<style scoped>
.interaction-toolbar { margin: 0; padding: 10px 13px; border-bottom: 1px solid var(--border); }.interaction-toolbar .select { width: 150px; }.unread-toggle { display: flex; align-items: center; gap: 6px; color: var(--muted); font-size: 10px; }.interaction-list { display: grid; }.interaction-list article { display: grid; grid-template-columns: 36px minmax(0,1fr) auto; align-items: start; gap: 11px; padding: 13px 15px; border-bottom: 1px solid rgba(31,61,84,.55); cursor: pointer; }.interaction-list article:hover { background: rgba(35,87,130,.08); }.interaction-list article.unread { background: rgba(37,131,239,.055); }.interaction-icon { width: 34px; height: 34px; display: grid; place-items: center; color: #55afff; border-radius: 9px; background: #102c45; }.interaction-main { min-width: 0; }.interaction-meta { display: flex; align-items: center; gap: 8px; color: var(--muted); font-size: 9px; }.interaction-meta strong { color: #dbe7f1; font-size: 10px; }.interaction-meta time { margin-left: auto; }.interaction-kind { padding: 2px 6px; border-radius: 4px; color: #8bc6ff; background: rgba(37,131,239,.13); }.interaction-sender { margin-top: 7px; color: #eef6ff; font-size: 12px; font-weight: 600; }.interaction-sender i { margin-left: 7px; color: var(--danger); font-size: 8px; font-style: normal; }.interaction-main p { margin: 5px 0; color: #afbfcc; font-size: 11px; line-height: 1.6; white-space: normal; }.interaction-main small { color: #61788d; font-size: 9px; }
</style>
