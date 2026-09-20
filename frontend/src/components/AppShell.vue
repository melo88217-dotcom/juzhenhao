<script setup lang="ts">
import {
  BarChart3,
  Bell,
  BookOpenCheck,
  Building2,
  ChevronDown,
  CircleUserRound,
  Database,
  FileVideo,
  Gauge,
  LogOut,
  MonitorCog,
  PackageSearch,
  Send,
  Settings,
  UsersRound,
} from '@lucide/vue'
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'

import { apiFetch, getStoredUser, logout } from '../api'
import type { CollectionSchedule, ExecutorCommand, InteractionSummary, RuntimeStatus } from '../types'

const route = useRoute()
const userOpen = ref(false)
const user = getStoredUser()
const runtime = ref<RuntimeStatus | null>(null)
const schedule = ref<CollectionSchedule | null>(null)
const commands = ref<ExecutorCommand[]>([])
const interactionSummary = ref<InteractionSummary>({ unread: 0, total: 0 })
const systemOnline = ref(true)
const IDLE_STATUS_INTERVAL_MS = 180_000
const ACTIVE_STATUS_INTERVAL_MS = 60_000
const MESSAGE_INTERVAL_MS = 180_000
let taskStatusTimer: number | undefined
let messageTimer: number | undefined
let staticStatusLoading = false
let taskStatusLoading = false
let messageLoading = false
let statusStopped = false

const navigation = [
  { path: '/', label: '仪表盘', icon: Gauge },
  { path: '/accounts', label: '账号管理', icon: UsersRound },
  { path: '/matrix-assets', label: '矩阵资产', icon: PackageSearch },
  { path: '/interactions', label: '消息中心', icon: Bell },
  { path: '/assets', label: '素材管理', icon: FileVideo },
  { path: '/publish', label: '矩阵发布', icon: Send },
  { path: '/tasks', label: '任务管理', icon: BookOpenCheck },
  { path: '/data', label: '数据中心', icon: BarChart3 },
  { path: '/executors', label: '执行终端', icon: MonitorCog },
  { path: '/settings', label: '系统设置', icon: Settings },
]

const currentTitle = computed(() => String(route.meta.title ?? '工作台'))
const currentNav = computed(() => navigation.find((item) => item.path === route.path))
const activeCommands = computed(() => commands.value.filter((item) => ['running', 'waiting_human'].includes(item.status)).length)
const queuedCommands = computed(() => commands.value.filter((item) => item.status === 'queued').length)
const dataModeText = computed(() => runtime.value?.data_mode === 'demo' ? '演示数据' : runtime.value?.data_mode === 'mixed' ? '混合数据' : '真实数据')
const scheduleText = computed(() => !schedule.value?.enabled ? '评论/私信监控已关闭' : '评论/私信监控：每 1 小时 + 0–5 分钟错峰')

function hasActiveWork() {
  return commands.value.some((item) => ['queued', 'running', 'waiting_human'].includes(item.status))
}

function clearStatusTimers() {
  if (taskStatusTimer !== undefined) window.clearTimeout(taskStatusTimer)
  if (messageTimer !== undefined) window.clearTimeout(messageTimer)
  taskStatusTimer = undefined
  messageTimer = undefined
}

function scheduleTaskStatus() {
  if (statusStopped || document.hidden) return
  if (taskStatusTimer !== undefined) window.clearTimeout(taskStatusTimer)
  const interval = hasActiveWork() ? ACTIVE_STATUS_INTERVAL_MS : IDLE_STATUS_INTERVAL_MS
  taskStatusTimer = window.setTimeout(() => {
    taskStatusTimer = undefined
    void loadTaskStatus()
  }, interval)
}

function scheduleMessages() {
  if (statusStopped || document.hidden) return
  if (messageTimer !== undefined) window.clearTimeout(messageTimer)
  messageTimer = window.setTimeout(() => {
    messageTimer = undefined
    void loadMessages()
  }, MESSAGE_INTERVAL_MS)
}

async function loadStaticStatus() {
  if (statusStopped || document.hidden || staticStatusLoading) return
  staticStatusLoading = true
  try {
    ;[runtime.value, schedule.value] = await Promise.all([
      apiFetch<RuntimeStatus>('/settings/runtime'),
      apiFetch<CollectionSchedule>('/settings/collection-schedule'),
    ])
    systemOnline.value = true
  } catch { systemOnline.value = false }
  finally {
    staticStatusLoading = false
  }
}

async function loadTaskStatus() {
  if (statusStopped || document.hidden || taskStatusLoading) return
  taskStatusLoading = true
  try {
    commands.value = await apiFetch<ExecutorCommand[]>('/executors/commands?limit=500')
    systemOnline.value = true
  } catch { systemOnline.value = false }
  finally {
    taskStatusLoading = false
    scheduleTaskStatus()
  }
}

async function loadMessages() {
  if (statusStopped || document.hidden || messageLoading) return
  messageLoading = true
  try {
    interactionSummary.value = await apiFetch<InteractionSummary>('/interactions/summary')
    systemOnline.value = true
  } catch { systemOnline.value = false }
  finally {
    messageLoading = false
    scheduleMessages()
  }
}

async function refreshAllStatus() {
  if (statusStopped || document.hidden) return
  clearStatusTimers()
  await Promise.all([loadStaticStatus(), loadTaskStatus(), loadMessages()])
}

function handleStatusVisibilityChange() {
  if (document.hidden) {
    clearStatusTimers()
    return
  }
  void refreshAllStatus()
}

function confirmLogout() {
  userOpen.value = false
  if (!window.confirm('确定退出当前管理账号吗？后台私信监控会继续运行。')) return
  logout()
}

onMounted(() => {
  document.addEventListener('visibilitychange', handleStatusVisibilityChange)
  void refreshAllStatus()
})
onUnmounted(() => {
  statusStopped = true
  clearStatusTimers()
  document.removeEventListener('visibilitychange', handleStatusVisibilityChange)
})
</script>

<template>
  <div class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <span class="brand-mark"><Building2 :size="25" :stroke-width="1.8" /></span>
        <span class="brand-copy"><strong>致雅传媒</strong><small>矩阵管理平台</small></span>
      </div>
      <div class="nav-label">工作台</div>
      <nav class="nav-list" aria-label="主导航">
        <RouterLink
          v-for="item in navigation"
          :key="item.path"
          :to="item.path"
          class="nav-item"
          :class="{ active: route.path === item.path }"
        >
          <component :is="item.icon" :size="18" :stroke-width="1.8" />
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>
      <div class="sidebar-spacer" />
      <div class="sidebar-security">
        <Database :size="15" />
        <span>局域网私有部署</span>
      </div>
    </aside>

    <section class="workspace">
      <header class="topbar">
        <div class="topbar-title">
          <component :is="currentNav?.icon || Gauge" :size="18" />
          <strong>{{ currentTitle }}</strong>
          <span class="topbar-date">{{ new Date().toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'short' }) }}</span>
        </div>
        <div class="topbar-actions">
          <span v-if="runtime" class="data-mode" :class="runtime.data_mode">{{ dataModeText }}</span>
          <RouterLink to="/interactions" class="icon-button notification" aria-label="消息中心">
            <Bell :size="18" />
            <span v-if="interactionSummary.unread">{{ interactionSummary.unread > 99 ? '99+' : interactionSummary.unread }}</span>
          </RouterLink>
          <button class="logout-button" title="退出当前管理账号，后台监控继续运行" @click="confirmLogout">
            <LogOut :size="15" />
            <span>退出登录</span>
          </button>
          <div class="user-menu">
            <button class="user-trigger" @click="userOpen = !userOpen">
              <span class="user-avatar">{{ user?.display_name?.slice(0, 1) || '致' }}</span>
              <span class="user-copy"><strong>{{ user?.display_name || '运营人员' }}</strong><small>{{ user?.role === 'super_admin' ? '超级管理员' : '运营人员' }}</small></span>
              <ChevronDown :size="14" />
            </button>
            <div v-if="userOpen" class="user-popover">
              <div><CircleUserRound :size="16" /> {{ user?.username }}</div>
              <button @click="confirmLogout"><LogOut :size="15" /> 退出登录</button>
            </div>
          </div>
        </div>
      </header>

      <main class="content-area">
        <slot />
      </main>

      <footer class="statusbar">
        <span><i class="status-dot" :class="systemOnline ? 'success' : 'danger'" /> {{ systemOnline ? '系统状态正常' : '服务器连接异常' }}</span>
        <span>执行中 <b>{{ activeCommands }}</b></span>
        <span>队列中 <b>{{ queuedCommands }}</b></span>
        <span class="statusbar-right">{{ scheduleText }}</span>
      </footer>
    </section>
  </div>
</template>
