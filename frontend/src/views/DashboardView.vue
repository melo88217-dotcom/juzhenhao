<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import {
  ArrowUpRight,
  CalendarDays,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Heart,
  Image as ImageIcon,
  MessageCircle,
  Play,
  RefreshCw,
  Search,
  Send,
  TrendingUp,
  UsersRound,
  Video,
  X,
} from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

import { apiFetch } from '../api'
import EChart from '../components/EChart.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import StatusBadge from '../components/StatusBadge.vue'
import type { Account, Dashboard, Platform, PublishTask } from '../types'
import { compactNumber, formatDate, platformMeta } from '../utils'

const data = ref<Dashboard | null>(null)
const loading = ref(true)
const error = ref('')
const days = ref(7)
const accounts = ref<Account[]>([])
const selectedAccountId = ref('')
const accountSelectorOpen = ref(false)
const accountSearch = ref('')
const accountPlatform = ref<Platform | ''>('')
const showExtendedTrend = ref(window.innerHeight >= 1000)
const showCalendar = ref(false)
const calendarLoading = ref(false)
const calendarError = ref('')
const calendarTasks = ref<PublishTask[]>([])
const calendarCursor = ref(new Date(new Date().getFullYear(), new Date().getMonth(), 1))
const selectedCalendarDate = ref(toDateKey(new Date()))

const statIcons = [UsersRound, TrendingUp, Play, ImageIcon, Heart, MessageCircle, Video]
const statTones = ['blue', 'green', 'cyan', 'teal', 'red', 'amber', 'violet']

const selectedAccount = computed(() => accounts.value.find((account) => account.id === selectedAccountId.value) || null)
const availablePlatforms = computed(() => Array.from(new Set(accounts.value.map((account) => account.platform))))
const filteredAccounts = computed(() => {
  const keyword = accountSearch.value.trim().toLowerCase()
  return accounts.value.filter((account) => {
    const matchesPlatform = !accountPlatform.value || account.platform === accountPlatform.value
    const matchesKeyword = !keyword || account.display_name.toLowerCase().includes(keyword) || account.handle.toLowerCase().includes(keyword)
    return matchesPlatform && matchesKeyword
  })
})

async function loadAccounts() {
  accounts.value = await apiFetch<Account[]>('/accounts')
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    let path = `/dashboard?days=${days.value}`
    if (selectedAccountId.value) path += `&account_id=${encodeURIComponent(selectedAccountId.value)}`
    data.value = await apiFetch<Dashboard>(path)
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '数据加载失败'
  } finally {
    loading.value = false
  }
}

async function selectAccount(accountId: string) {
  selectedAccountId.value = accountId
  accountSelectorOpen.value = false
  accountSearch.value = ''
  accountPlatform.value = ''
  await load()
}

function scopedTask(task: PublishTask): PublishTask | null {
  if (!selectedAccountId.value) return task
  const jobs = task.jobs.filter((job) => job.account_id === selectedAccountId.value)
  if (!jobs.length) return null
  return { ...task, status: jobs[0].status, jobs }
}

const scopedRecentTasks = computed(() => (data.value?.recent_tasks || [])
  .map(scopedTask)
  .filter((task): task is PublishTask => task !== null))

const calendarScopedTasks = computed(() => calendarTasks.value
  .map(scopedTask)
  .filter((task): task is PublishTask => task !== null))

const visiblePlatforms = computed(() => {
  const platforms = data.value?.platforms || []
  return selectedAccount.value ? platforms.filter((item) => item.platform === selectedAccount.value?.platform) : platforms
})

const platformOption = computed<EChartsOption>(() => ({
  backgroundColor: 'transparent',
  grid: { left: 44, right: 14, top: 24, bottom: 29 },
  tooltip: { trigger: 'axis', backgroundColor: '#0c1d2e', borderColor: '#244861', textStyle: { color: '#dbe9f5', fontSize: 10 } },
  xAxis: {
    type: 'category',
    data: visiblePlatforms.value.map((item) => platformMeta[item.platform].name),
    axisLine: { lineStyle: { color: '#294158' } },
    axisTick: { show: false },
    axisLabel: { color: '#7e92a6', fontSize: 10 },
  },
  yAxis: {
    type: 'value',
    splitLine: { lineStyle: { color: 'rgba(75,112,143,.18)' } },
    axisLabel: { color: '#597087', fontSize: 9, formatter: (value: number) => `${value / 10000}万` },
  },
  legend: { top: 0, right: 8, itemWidth: 8, itemHeight: 8, textStyle: { color: '#7e92a6', fontSize: 9 } },
  series: [
    {
      name: '视频播放',
      type: 'bar',
      stack: 'plays',
      barWidth: 22,
      data: visiblePlatforms.value.map((item) => ({ value: item.video_plays || 0, itemStyle: { color: platformMeta[item.platform].color } })),
    },
    {
      name: '图文播放',
      type: 'bar',
      stack: 'plays',
      barWidth: 22,
      data: visiblePlatforms.value.map((item) => ({ value: item.image_plays || 0, itemStyle: { color: '#49c9e8', borderRadius: [3, 3, 0, 0] } })),
    },
  ],
}))

const totalCalendar = computed(() => data.value?.calendar.reduce((sum, item) => sum + item.count, 0) || 0)

function toDateKey(date: Date) {
  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

function taskDateKey(task: PublishTask) {
  return toDateKey(new Date(task.scheduled_at || task.created_at))
}

const calendarTitle = computed(() => new Intl.DateTimeFormat('zh-CN', {
  year: 'numeric',
  month: 'long',
}).format(calendarCursor.value))

const calendarDays = computed(() => {
  const year = calendarCursor.value.getFullYear()
  const month = calendarCursor.value.getMonth()
  const firstDay = new Date(year, month, 1)
  const gridStart = new Date(year, month, 1 - firstDay.getDay())

  return Array.from({ length: 42 }, (_, index) => {
    const date = new Date(gridStart)
    date.setDate(gridStart.getDate() + index)
    const key = toDateKey(date)
    const tasks = calendarScopedTasks.value.filter((task) => taskDateKey(task) === key)
    return {
      key,
      number: date.getDate(),
      currentMonth: date.getMonth() === month,
      today: key === toDateKey(new Date()),
      tasks,
    }
  })
})

const selectedDayTasks = computed(() => calendarScopedTasks.value
  .filter((task) => taskDateKey(task) === selectedCalendarDate.value)
  .sort((left, right) => (left.scheduled_at || left.created_at).localeCompare(right.scheduled_at || right.created_at)))

async function openCalendar() {
  const today = new Date()
  calendarCursor.value = new Date(today.getFullYear(), today.getMonth(), 1)
  selectedCalendarDate.value = toDateKey(today)
  showCalendar.value = true
  calendarLoading.value = true
  calendarError.value = ''
  try {
    calendarTasks.value = await apiFetch<PublishTask[]>('/tasks')
  } catch (reason) {
    calendarError.value = reason instanceof Error ? reason.message : '日历任务加载失败'
  } finally {
    calendarLoading.value = false
  }
}

function closeCalendar() {
  showCalendar.value = false
}

function changeCalendarMonth(offset: number) {
  const next = new Date(calendarCursor.value.getFullYear(), calendarCursor.value.getMonth() + offset, 1)
  calendarCursor.value = next
  selectedCalendarDate.value = toDateKey(next)
}

function goToToday() {
  const today = new Date()
  calendarCursor.value = new Date(today.getFullYear(), today.getMonth(), 1)
  selectedCalendarDate.value = toDateKey(today)
}

function handleKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape' && showCalendar.value) closeCalendar()
  else if (event.key === 'Escape') accountSelectorOpen.value = false
}

const trendOption = computed<EChartsOption>(() => ({
  grid: { left: 46, right: 18, top: 16, bottom: 24 },
  tooltip: { trigger: 'axis', backgroundColor: '#0c1d2e', borderColor: '#244861', textStyle: { color: '#dbe9f5', fontSize: 10 } },
  xAxis: { type: 'category', data: data.value?.trend.map((item) => item.date.slice(5).replace('-', '/')) || [], boundaryGap: false, axisLine: { lineStyle: { color: '#294158' } }, axisTick: { show: false }, axisLabel: { color: '#6f8497', fontSize: 9 } },
  yAxis: { type: 'value', splitLine: { lineStyle: { color: 'rgba(75,112,143,.16)' } }, axisLabel: { color: '#597087', fontSize: 9, formatter: (value: number) => compactNumber(value) } },
  series: [{ type: 'line', smooth: .32, showSymbol: false, data: data.value?.trend.map((item) => item.followers || 0) || [], lineStyle: { width: 2, color: '#39a5ff' }, areaStyle: { color: 'rgba(49,149,238,.14)' } }],
}))

function updateViewportMode() { showExtendedTrend.value = window.innerHeight >= 1000 }
onMounted(async () => {
  window.addEventListener('resize', updateViewportMode)
  window.addEventListener('keydown', handleKeydown)
  await Promise.all([loadAccounts(), load()])
})
onBeforeUnmount(() => { window.removeEventListener('resize', updateViewportMode); window.removeEventListener('keydown', handleKeydown) })
</script>

<template>
  <div v-if="loading" class="loading">正在汇总矩阵数据</div>
  <div v-else-if="error" class="error-banner">{{ error }} <button class="button ghost small" @click="load">重试</button></div>
  <div v-else-if="data" class="dashboard-page">
    <section class="dashboard-scope">
      <div class="scope-copy">
        <span>当前查看</span>
        <strong>{{ selectedAccount ? selectedAccount.display_name : `全部账号（${accounts.length}）` }}</strong>
        <small v-if="selectedAccount"><PlatformBadge :platform="selectedAccount.platform" compact /> @{{ selectedAccount.handle }}</small>
        <small v-else>汇总全部未归档账号的数据</small>
      </div>
      <div class="account-selector">
        <button class="button account-scope-trigger" @click="accountSelectorOpen = !accountSelectorOpen">
          <UsersRound :size="14" /> {{ selectedAccount ? selectedAccount.display_name : '选择账号' }} <ChevronDown :size="14" />
        </button>
        <button v-if="selectedAccount" class="button ghost small" @click="selectAccount('')">恢复全部账号</button>
        <div v-if="accountSelectorOpen" class="account-scope-menu">
          <div class="scope-search"><Search :size="14" /><input v-model="accountSearch" class="input" placeholder="搜索账号名称或账号ID" /></div>
          <select v-model="accountPlatform" class="select">
            <option value="">全部平台</option>
            <option v-for="platform in availablePlatforms" :key="platform" :value="platform">{{ platformMeta[platform].name }}</option>
          </select>
          <div class="scope-options">
            <button :class="{ selected: !selectedAccountId }" @click="selectAccount('')"><span class="scope-all-icon"><UsersRound :size="15" /></span><span><strong>全部账号</strong><small>{{ accounts.length }} 个账号汇总</small></span><Check v-if="!selectedAccountId" :size="14" /></button>
            <button v-for="account in filteredAccounts" :key="account.id" :class="{ selected: selectedAccountId === account.id }" @click="selectAccount(account.id)">
              <PlatformBadge :platform="account.platform" compact /><span><strong>{{ account.display_name }}</strong><small>@{{ account.handle }}</small></span><Check v-if="selectedAccountId === account.id" :size="14" />
            </button>
            <div v-if="!filteredAccounts.length" class="scope-empty">没有匹配的账号</div>
          </div>
        </div>
      </div>
    </section>

    <section class="stats-grid">
      <article v-for="(stat, index) in data.stats" :key="stat.key" class="stat-card">
        <span class="stat-icon" :class="statTones[index]"><component :is="statIcons[index]" :size="21" /></span>
        <div class="stat-main"><span>{{ stat.label }}</span><strong>{{ compactNumber(stat.value) }}</strong><small v-if="stat.delta !== null" :class="{ positive: stat.delta >= 0 }">较昨日 {{ stat.delta >= 0 ? '+' : '' }}{{ compactNumber(stat.delta) }}</small><small v-else>更新于 {{ formatDate(stat.updated_at) }}</small></div>
      </article>
    </section>

    <section class="dashboard-top">
      <Panel title="平台数据对比" :subtitle="selectedAccount ? `${selectedAccount.display_name} · ${platformMeta[selectedAccount.platform].name}` : `按已采集单条作品汇总近${days}日视频/图文播放`">
        <template #actions>
          <div class="segmented"><button :class="{ active: days === 7 }" @click="days = 7; load()">近7日</button><button :class="{ active: days === 30 }" @click="days = 30; load()">近30日</button></div>
        </template>
        <EChart :option="platformOption" height="214px" />
      </Panel>

      <Panel title="发布日历 / 近7日" :subtitle="`共 ${totalCalendar} 个矩阵发布任务`">
        <template #actions><button class="button ghost small" @click="openCalendar"><CalendarDays :size="14" /> 查看日历</button></template>
        <div class="calendar-grid">
          <article v-for="day in data.calendar" :key="day.date" :class="{ today: day.date === new Date().toISOString().slice(0, 10) }">
            <header><strong>{{ day.date.slice(5).replace('-', '/') }}</strong><span>{{ ['日','一','二','三','四','五','六'][new Date(day.date).getDay()] }}</span></header>
            <div v-if="day.count" class="calendar-events">
              <span v-if="day.completed" class="done">已发布 {{ day.completed }}</span>
              <span v-if="day.count - day.completed - day.failed" class="running">执行中 {{ day.count - day.completed - day.failed }}</span>
              <span v-if="day.failed" class="failed">异常 {{ day.failed }}</span>
            </div>
            <div v-else class="calendar-empty">暂无计划</div>
          </article>
        </div>
        <div class="calendar-legend"><span><i class="blue" />执行中</span><span><i class="green" />已发布</span><span><i class="red" />异常</span><RouterLink to="/tasks">全部任务 <ArrowUpRight :size="12" /></RouterLink></div>
      </Panel>
    </section>

    <section class="dashboard-bottom">
      <Panel title="任务状态概览" subtitle="实时同步执行端任务状态" flush>
        <template #actions><RouterLink class="button ghost small" to="/tasks">查看全部</RouterLink></template>
        <div class="table-wrap dashboard-table">
          <table class="data-table">
            <thead><tr><th>任务</th><th>账号</th><th>状态</th><th>进度</th><th>时间</th></tr></thead>
            <tbody><tr v-for="task in scopedRecentTasks.slice(0, 5)" :key="task.id">
              <td><span class="table-title">{{ task.name }}</span><span class="table-subtitle">{{ task.jobs.length }} 个发布账号</span></td>
              <td><div class="platform-stack"><PlatformBadge v-for="job in task.jobs.slice(0, 3)" :key="job.id" :platform="job.platform as Platform" compact /></div></td>
              <td><StatusBadge :status="task.status" /></td>
              <td><div class="progress"><i :style="{ width: `${Math.round(task.jobs.reduce((sum, job) => sum + job.progress, 0) / Math.max(task.jobs.length, 1))}%` }" /></div></td>
              <td>{{ formatDate(task.scheduled_at || task.created_at) }}</td>
            </tr></tbody>
          </table>
        </div>
      </Panel>

      <Panel title="账号健康度" subtitle="登录状态与最近同步结果">
        <template #actions><RouterLink class="button ghost small" to="/accounts"><RefreshCw :size="12" /> 管理</RouterLink></template>
        <div class="health-list">
          <article v-for="account in data.account_health.slice(0, 5)" :key="account.id">
            <span class="avatar">{{ account.display_name.slice(0, 1) }}</span>
            <div><strong>{{ account.display_name }}</strong><small>{{ platformMeta[account.platform].name }} · {{ formatDate(account.last_synced_at) }}</small></div>
            <span class="health-score" :class="account.health_status">{{ account.health_status === 'healthy' ? '健康' : account.health_status === 'warning' ? '预警' : '离线' }}</span>
          </article>
        </div>
      </Panel>

      <Panel title="快速矩阵发布" subtitle="选择素材，系统拆分平台任务">
        <div class="quick-publish">
          <div class="upload-drop"><Send :size="24" /><strong>创建矩阵发布任务</strong><span>自动填写，最终由运营确认提交</span></div>
          <div class="quick-platforms"><PlatformBadge v-for="platform in (Object.keys(platformMeta) as Platform[])" :key="platform" :platform compact /></div>
          <RouterLink class="button primary quick-button" to="/publish"><Send :size="14" /> 立即创建</RouterLink>
          <p><CircleAlert :size="11" /> 遇到验证码或页面变化将自动暂停</p>
        </div>
      </Panel>
    </section>

    <Panel v-if="showExtendedTrend" class="trend-panel" title="矩阵粉丝增长趋势" subtitle="近30日每日账号快照聚合">
      <EChart :option="trendOption" height="170px" />
    </Panel>

    <div v-if="showCalendar" class="modal-backdrop" @click.self="closeCalendar">
      <section class="modal calendar-modal" role="dialog" aria-modal="true" aria-labelledby="calendar-dialog-title">
        <header class="modal-header calendar-modal-header">
          <div><h2 id="calendar-dialog-title">发布日历</h2><p>按计划时间查看全部矩阵发布任务</p></div>
          <button class="icon-button" aria-label="关闭日历" @click="closeCalendar"><X :size="18" /></button>
        </header>
        <div class="modal-body calendar-modal-body">
          <div class="calendar-toolbar">
            <button class="icon-button" aria-label="上个月" @click="changeCalendarMonth(-1)"><ChevronLeft :size="18" /></button>
            <strong>{{ calendarTitle }}</strong>
            <button class="icon-button" aria-label="下个月" @click="changeCalendarMonth(1)"><ChevronRight :size="18" /></button>
            <button class="button small" @click="goToToday">今天</button>
          </div>
          <div v-if="calendarError" class="error-banner">{{ calendarError }}</div>
          <div class="calendar-dialog-layout">
            <div class="month-calendar">
              <div class="month-weekdays"><span v-for="weekday in ['日', '一', '二', '三', '四', '五', '六']" :key="weekday">{{ weekday }}</span></div>
              <div v-if="calendarLoading" class="calendar-dialog-loading">正在加载任务…</div>
              <div v-else class="month-grid">
                <button
                  v-for="day in calendarDays"
                  :key="day.key"
                  class="month-day"
                  :class="{ muted: !day.currentMonth, today: day.today, selected: day.key === selectedCalendarDate }"
                  @click="selectedCalendarDate = day.key"
                >
                  <span>{{ day.number }}</span>
                  <small v-if="day.tasks.length">{{ day.tasks.length }} 个任务</small>
                  <i v-if="day.tasks.some(task => task.status === 'failed' || task.status === 'partial_success')" class="failed" />
                  <i v-else-if="day.tasks.some(task => task.status === 'published')" class="done" />
                  <i v-else-if="day.tasks.length" class="running" />
                </button>
              </div>
            </div>
            <aside class="selected-day-panel">
              <header><div><strong>{{ selectedCalendarDate }}</strong><span>{{ selectedDayTasks.length }} 个任务</span></div></header>
              <div v-if="selectedDayTasks.length" class="selected-task-list">
                <article v-for="task in selectedDayTasks" :key="task.id">
                  <div><strong>{{ task.name }}</strong><small>{{ formatDate(task.scheduled_at || task.created_at) }} · {{ task.jobs.length }} 个账号</small></div>
                  <StatusBadge :status="task.status" />
                </article>
              </div>
              <div v-else class="selected-day-empty"><CalendarDays :size="22" /><span>当天暂无发布任务</span></div>
            </aside>
          </div>
        </div>
        <footer class="modal-footer"><button class="button" @click="closeCalendar">关闭</button><RouterLink class="button primary" to="/tasks" @click="closeCalendar">进入任务管理</RouterLink></footer>
      </section>
    </div>

  </div>
</template>

<style scoped>
.dashboard-page { display: grid; gap: 10px; }
.dashboard-scope { min-height: 54px; display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 8px 12px; border: 1px solid var(--border); border-radius: 9px; background: linear-gradient(120deg, rgba(18, 46, 72, .92), rgba(9, 29, 47, .92)); }
.scope-copy { min-width: 0; display: grid; grid-template-columns: auto auto; align-items: center; gap: 3px 8px; }.scope-copy > span { color: #6f879b; font-size: 9px; }.scope-copy > strong { color: #eff7fd; font-size: 12px; }.scope-copy > small { grid-column: 1 / -1; display: flex; align-items: center; gap: 6px; color: #6f879b; font-size: 8px; }.scope-copy :deep(.platform-badge i) { width: 17px; height: 17px; border-radius: 4px; font-size: 7px; }.scope-copy :deep(.platform-badge span) { display: none; }
.account-selector { position: relative; display: flex; align-items: center; gap: 5px; }.account-scope-trigger { min-width: 150px; justify-content: space-between; }.account-scope-menu { position: absolute; z-index: 30; right: 0; top: 40px; width: 330px; display: grid; grid-template-columns: 1fr 110px; gap: 8px; padding: 10px; border: 1px solid #28506f; border-radius: 9px; background: #0b1c2d; box-shadow: 0 20px 48px rgba(0,0,0,.42); }.scope-search { position: relative; }.scope-search svg { position: absolute; z-index: 1; left: 10px; top: 11px; color: #60778c; }.scope-search .input { padding-left: 31px; }.scope-options { grid-column: 1 / -1; max-height: 280px; overflow: auto; display: grid; gap: 4px; padding-top: 3px; }.scope-options > button { min-width: 0; display: grid; grid-template-columns: 28px minmax(0, 1fr) 18px; align-items: center; gap: 8px; min-height: 43px; padding: 6px 8px; border: 1px solid transparent; border-radius: 7px; color: #8da1b4; text-align: left; background: transparent; cursor: pointer; }.scope-options > button:hover { color: #dce8f2; background: #102a40; }.scope-options > button.selected { color: #eaf4fc; border-color: #2d6c9b; background: rgba(37,131,239,.13); }.scope-options > button > span:nth-child(2) { min-width: 0; display: grid; gap: 3px; }.scope-options strong, .scope-options small { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }.scope-options strong { font-size: 10px; }.scope-options small { color: #61788c; font-size: 8px; }.scope-options :deep(.platform-badge i), .scope-all-icon { width: 26px; height: 26px; display: grid; place-items: center; border-radius: 6px; }.scope-options :deep(.platform-badge span) { display: none; }.scope-all-icon { color: #72b7f3; background: #143a59; }.scope-empty { padding: 18px; color: #657b8e; text-align: center; font-size: 9px; }
.stats-grid { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; }
.stat-card { min-width: 0; height: 88px; display: flex; align-items: center; gap: 9px; padding: 11px; border: 1px solid var(--border); border-radius: 10px; background: linear-gradient(145deg, rgba(17, 39, 61, .95), rgba(10, 27, 44, .95)); box-shadow: inset 0 1px 0 rgba(255,255,255,.018), 0 10px 24px rgba(0,0,0,.15); }
.stat-icon { width: 36px; height: 36px; flex: 0 0 36px; display: grid; place-items: center; border-radius: 9px; color: #58a9ff; background: rgba(39, 131, 239, .14); }
.stat-icon.green { color: #40e497; background: rgba(39,217,139,.13); }.stat-icon.cyan { color: #49c9e8; background: rgba(56,203,232,.13); }.stat-icon.teal { color: #48dfd5; background: rgba(72,223,213,.13); }.stat-icon.red { color: #ff6e76; background: rgba(255,94,104,.13); }.stat-icon.amber { color: #f6b44c; background: rgba(245,170,47,.13); }.stat-icon.violet { color: #b28cff; background: rgba(141,101,255,.14); }
.stat-main { min-width: 0; display: grid; gap: 3px; }
.stat-main > span { color: #8fa3b5; font-size: 8.5px; white-space: nowrap; }
.stat-main strong { overflow: hidden; color: #f3f8fd; font-size: clamp(16px, 1.3vw, 21px); line-height: 1.15; white-space: nowrap; text-overflow: ellipsis; }
.stat-main small { color: #5c7387; font-size: 8px; white-space: nowrap; }
.stat-main small.positive { color: var(--success); }
.dashboard-top { display: grid; grid-template-columns: .92fr 1.08fr; gap: 10px; }
.calendar-grid { min-height: 214px; display: grid; grid-template-columns: repeat(7, 1fr); border: 1px solid var(--border); border-radius: 7px; overflow: hidden; }
.calendar-grid article { min-width: 0; border-right: 1px solid var(--border); background: rgba(6, 20, 33, .38); }
.calendar-grid article:last-child { border: 0; }
.calendar-grid article.today { background: linear-gradient(180deg, rgba(28, 103, 182, .46), rgba(16, 56, 94, .4)); }
.calendar-grid header { height: 45px; display: grid; place-content: center; gap: 2px; text-align: center; border-bottom: 1px solid var(--border); }
.calendar-grid header strong { font-size: 11px; }.calendar-grid header span { color: #71869a; font-size: 8px; }
.calendar-events { display: grid; gap: 5px; padding: 8px 6px; }
.calendar-events span { overflow: hidden; padding: 5px 4px; border-radius: 4px; font-size: 8px; text-align: center; white-space: nowrap; }
.calendar-events .done { color: #7cebb5; background: rgba(39,217,139,.11); }.calendar-events .running { color: #8ec5ff; background: rgba(37,131,239,.17); }.calendar-events .failed { color: #ff9298; background: rgba(255,94,104,.12); }
.calendar-empty { margin: 9px 6px; padding: 5px 2px; border-radius: 4px; color: #52687c; background: #13283a; font-size: 8px; text-align: center; }
.calendar-legend { display: flex; align-items: center; gap: 14px; min-height: 31px; margin-top: 8px; padding: 0 9px; border: 1px solid var(--border); border-radius: 6px; color: #71869a; font-size: 8px; }
.calendar-legend span { display: flex; align-items: center; gap: 5px; }.calendar-legend i { width: 6px; height: 6px; border-radius: 50%; }.calendar-legend i.blue { background: #2583ef; }.calendar-legend i.green { background: var(--success); }.calendar-legend i.red { background: var(--danger); }
.calendar-legend a { margin-left: auto; display: flex; align-items: center; gap: 4px; color: #9eb1c3; }
.dashboard-bottom { display: grid; grid-template-columns: 1.5fr .84fr .76fr; gap: 10px; }
.dashboard-bottom :deep(.panel) { min-height: 252px; }
.dashboard-table { max-height: none; }
.dashboard-table .data-table td { height: 39px; padding-block: 5px; }
.platform-stack { display: flex; gap: 3px; }.platform-stack :deep(.platform-badge i) { width: 20px; height: 20px; border-radius: 6px; font-size: 8px; }
.health-list { display: grid; gap: 6px; }
.health-list article { min-width: 0; display: grid; grid-template-columns: auto 1fr auto; align-items: center; gap: 8px; min-height: 34px; padding: 5px 7px; border: 1px solid rgba(38,72,98,.66); border-radius: 7px; background: rgba(11, 30, 47, .68); }
.health-list article > div { min-width: 0; display: grid; gap: 3px; }.health-list strong { overflow: hidden; color: #d9e5ef; font-size: 9.5px; white-space: nowrap; text-overflow: ellipsis; }.health-list small { color: #5f7488; font-size: 7.5px; white-space: nowrap; }
.health-score { font-size: 8px; }.health-score.healthy { color: var(--success); }.health-score.warning { color: var(--warning); }.health-score.offline { color: var(--danger); }
.quick-publish { display: grid; gap: 9px; }.upload-drop { min-height: 82px; display: grid; place-content: center; justify-items: center; gap: 4px; border: 1px dashed #315470; border-radius: 7px; color: #7f9ab0; background: rgba(8, 24, 38, .5); }.upload-drop strong { color: #c8d6e2; font-size: 10px; }.upload-drop span { color: #5e7488; font-size: 7.5px; }.quick-platforms { display: flex; justify-content: center; gap: 6px; }.quick-platforms :deep(.platform-badge i) { width: 27px; height: 27px; }.quick-button { width: 100%; }.quick-publish p { display: flex; align-items: center; justify-content: center; gap: 4px; margin: 0; color: #5e7385; font-size: 7.5px; }
.trend-panel { min-height: 220px; }
.calendar-modal { width: min(1020px, calc(100vw - 48px)); max-height: 92vh; overflow: hidden; }
.calendar-modal-header > div { display: grid; gap: 4px; }.calendar-modal-header p { margin: 0; color: var(--muted); font-size: 9px; }
.calendar-modal-body { overflow: auto; }
.calendar-toolbar { display: flex; align-items: center; gap: 5px; margin-bottom: 12px; }.calendar-toolbar strong { min-width: 110px; text-align: center; font-size: 14px; }.calendar-toolbar .button { margin-left: 6px; }
.calendar-dialog-layout { display: grid; grid-template-columns: minmax(0, 1fr) 260px; gap: 14px; }
.month-calendar { overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: rgba(6, 20, 33, .45); }
.month-weekdays, .month-grid { display: grid; grid-template-columns: repeat(7, 1fr); }.month-weekdays { height: 30px; border-bottom: 1px solid var(--border); }.month-weekdays span { display: grid; place-items: center; color: #71869a; font-size: 9px; }
.month-day { position: relative; min-width: 0; min-height: 72px; display: flex; flex-direction: column; gap: 7px; padding: 8px; border: 0; border-right: 1px solid var(--border); border-bottom: 1px solid var(--border); color: #d8e5ef; background: transparent; text-align: left; cursor: pointer; }.month-day:nth-child(7n) { border-right: 0; }.month-day:nth-last-child(-n + 7) { border-bottom: 0; }.month-day:hover { background: rgba(37, 131, 239, .09); }.month-day.muted { color: #50677b; background: rgba(5, 16, 27, .35); }.month-day.today > span { width: 22px; height: 22px; display: grid; place-items: center; margin: -4px; border-radius: 50%; color: white; background: var(--primary); }.month-day.selected { box-shadow: inset 0 0 0 2px #3a91e8; background: rgba(37, 131, 239, .12); }.month-day small { overflow: hidden; color: #7790a5; font-size: 8px; white-space: nowrap; text-overflow: ellipsis; }.month-day i { position: absolute; right: 8px; bottom: 8px; width: 6px; height: 6px; border-radius: 50%; }.month-day i.running { background: var(--primary); }.month-day i.done { background: var(--success); }.month-day i.failed { background: var(--danger); }
.calendar-dialog-loading { min-height: 432px; display: grid; place-items: center; color: var(--muted); font-size: 10px; }
.selected-day-panel { min-height: 463px; overflow: hidden; border: 1px solid var(--border); border-radius: 8px; background: rgba(7, 22, 35, .62); }.selected-day-panel > header { min-height: 52px; display: flex; align-items: center; padding: 10px 12px; border-bottom: 1px solid var(--border); }.selected-day-panel > header div { display: grid; gap: 4px; }.selected-day-panel > header strong { font-size: 12px; }.selected-day-panel > header span { color: var(--muted); font-size: 9px; }
.selected-task-list { max-height: 410px; overflow: auto; display: grid; align-content: start; gap: 7px; padding: 9px; }.selected-task-list article { display: grid; gap: 8px; padding: 9px; border: 1px solid rgba(38,72,98,.7); border-radius: 7px; background: rgba(12, 34, 53, .78); }.selected-task-list article > div { min-width: 0; display: grid; gap: 4px; }.selected-task-list strong { overflow: hidden; font-size: 10px; white-space: nowrap; text-overflow: ellipsis; }.selected-task-list small { color: #6d8397; font-size: 8px; }.selected-day-empty { min-height: 390px; display: grid; place-content: center; justify-items: center; gap: 8px; color: #5f768a; font-size: 9px; }
@media (max-width: 1500px) { .stats-grid { grid-template-columns: repeat(4, 1fr); } }
@media (max-width: 1280px) { .stats-grid { grid-template-columns: repeat(3, 1fr); }.dashboard-top, .dashboard-bottom { grid-template-columns: 1fr; } }
</style>
