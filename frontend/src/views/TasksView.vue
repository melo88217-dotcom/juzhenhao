<script setup lang="ts">
import { ChevronDown, ChevronRight, RefreshCw, Search, Trash2 } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'

import { apiFetch } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import PlatformBadge from '../components/PlatformBadge.vue'
import StatusBadge from '../components/StatusBadge.vue'
import type { JobStatus, PublishTask } from '../types'
import { formatDate } from '../utils'

const tasks = ref<PublishTask[]>([])
const loading = ref(true)
const keyword = ref('')
const status = ref<JobStatus | ''>('')
const expanded = ref(new Set<string>())
const message = ref('')
const error = ref('')

const filtered = computed(() => tasks.value.filter((task) => (!keyword.value || task.name.includes(keyword.value)) && (!status.value || task.status === status.value)))

async function load() {
  loading.value = true
  try { tasks.value = await apiFetch<PublishTask[]>('/tasks') }
  catch (reason) { error.value = reason instanceof Error ? reason.message : '加载失败' }
  finally { loading.value = false }
}

function toggle(id: string) {
  const next = new Set(expanded.value)
  next.has(id) ? next.delete(id) : next.add(id)
  expanded.value = next
}

async function action(task: PublishTask, jobId: string, kind: 'confirm' | 'retry') {
  error.value = ''; message.value = ''
  try {
    const init: RequestInit = { method: 'POST' }
    if (kind === 'confirm') {
      const job = task.jobs.find((item) => item.id === jobId)
      const entered = window.prompt('可选：粘贴已发布作品链接，便于后续追踪', job?.platform_url || '')
      if (entered === null) return
      init.body = JSON.stringify({ platform_url: entered.trim() || null })
    }
    const updated = await apiFetch<PublishTask>(`/tasks/${task.id}/jobs/${jobId}/${kind}`, init)
    tasks.value = tasks.value.map((item) => item.id === updated.id ? updated : item)
    message.value = kind === 'confirm' ? '已记录人工确认结果' : '失败任务已重新进入执行队列'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '操作失败' }
}

async function removeTask(task: PublishTask) {
  if (!window.confirm(`确定删除任务“${task.name}”及其全部发布数据吗？此操作不可恢复。`)) return
  error.value = ''; message.value = ''
  try {
    await apiFetch<void>(`/tasks/${task.id}`, { method: 'DELETE' })
    tasks.value = tasks.value.filter((item) => item.id !== task.id)
    const next = new Set(expanded.value)
    next.delete(task.id)
    expanded.value = next
    message.value = '发布任务及对应发布数据已删除'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '删除失败' }
}

onMounted(load)
</script>

<template>
  <PageHeading title="任务管理" description="跟踪矩阵发布任务、平台子任务与人工确认节点">
    <button class="button" @click="load"><RefreshCw :size="14" /> 刷新状态</button>
    <RouterLink class="button primary" to="/publish">新建发布任务</RouterLink>
  </PageHeading>
  <div v-if="message" class="success-banner">{{ message }}</div><div v-if="error" class="error-banner">{{ error }}</div>
  <Panel title="发布任务" :subtitle="`共 ${tasks.length} 个任务，${tasks.filter(t => t.status === 'waiting_confirmation').length} 个等待确认`" flush>
    <div class="toolbar task-toolbar"><div class="search-box"><Search :size="14" /><input v-model="keyword" class="input" placeholder="搜索任务名称" /></div><select v-model="status" class="select"><option value="">全部状态</option><option value="pending">待执行</option><option value="running">执行中</option><option value="waiting_confirmation">待确认</option><option value="published">已发布</option><option value="failed">失败</option></select><div class="toolbar-spacer" /><span class="tag">最终发布需人工确认</span></div>
    <div v-if="loading" class="loading">正在加载任务</div>
    <div v-else class="table-wrap">
      <table class="data-table task-table">
        <thead><tr><th></th><th>任务名称</th><th>素材</th><th>平台任务</th><th>状态</th><th>整体进度</th><th>计划时间</th><th>创建时间</th><th>操作</th></tr></thead>
        <tbody>
          <template v-for="task in filtered" :key="task.id">
            <tr class="task-row" @click="toggle(task.id)">
              <td><component :is="expanded.has(task.id) ? ChevronDown : ChevronRight" :size="14" /></td>
              <td><span class="table-title">{{ task.name }}</span><span class="table-subtitle">{{ task.id.slice(0, 8) }}</span></td>
              <td>{{ task.asset.title }}</td>
              <td><span class="platform-count">{{ task.jobs.length }} 个账号</span></td>
              <td><StatusBadge :status="task.status" /></td>
              <td><div class="progress-line"><div class="progress"><i :style="{ width: `${Math.round(task.jobs.reduce((sum, job) => sum + job.progress, 0) / Math.max(task.jobs.length, 1))}%` }" /></div><span>{{ Math.round(task.jobs.reduce((sum, job) => sum + job.progress, 0) / Math.max(task.jobs.length, 1)) }}%</span></div></td>
              <td>{{ formatDate(task.scheduled_at) }}</td><td>{{ formatDate(task.created_at) }}</td>
              <td><button class="task-delete" title="删除任务" @click.stop="removeTask(task)"><Trash2 :size="14" /> 删除</button></td>
            </tr>
            <tr v-if="expanded.has(task.id)" class="job-detail-row"><td colspan="9"><div class="job-list">
              <article v-for="job in task.jobs" :key="job.id">
                <PlatformBadge v-if="job.platform" :platform="job.platform" /><div class="job-account"><strong>{{ job.account_name }}</strong><small>{{ job.error_message || job.requires_human_reason || '执行状态正常' }}</small></div><StatusBadge :status="job.status" /><div class="progress"><i :style="{ width: `${job.progress}%` }" /></div><button v-if="job.status === 'waiting_confirmation'" class="button primary small" @click.stop="action(task, job.id, 'confirm')">确认已发布</button><button v-else-if="job.status === 'failed'" class="button small" @click.stop="action(task, job.id, 'retry')">重新执行</button><span v-else class="job-placeholder">—</span>
              </article>
            </div></td></tr>
          </template>
        </tbody>
      </table>
    </div>
  </Panel>
</template>

<style scoped>
.task-toolbar { margin: 0; padding: 11px 13px; border-bottom: 1px solid var(--border); }.search-box { position: relative; }.search-box svg { position: absolute; z-index: 1; left: 10px; top: 11px; color: #60778c; }.search-box .input { padding-left: 31px; }.task-row { cursor: pointer; }.task-row > td:first-child { width: 34px; color: #668096; }.platform-count { padding: 4px 7px; border-radius: 5px; color: #83a2bb; background: #132b40; font-size: 9px; }.progress-line { display: flex; align-items: center; gap: 6px; }.progress-line span { color: #71879a; font-size: 8px; }.job-detail-row td { height: auto; padding: 0 12px 10px 46px; background: rgba(4, 15, 24, .42); }.job-list { display: grid; gap: 5px; padding: 7px; border-left: 2px solid #244963; }.job-list article { display: grid; grid-template-columns: 96px minmax(150px, 1fr) 76px 90px 90px; align-items: center; gap: 10px; min-height: 38px; padding: 5px 8px; border: 1px solid rgba(32,65,89,.6); border-radius: 6px; background: rgba(10,28,44,.7); }.job-account { min-width: 0; display: grid; gap: 3px; }.job-account strong { color: #c4d2dd; font-size: 9px; }.job-account small { overflow: hidden; color: #657b8e; font-size: 8px; white-space: nowrap; text-overflow: ellipsis; }.job-placeholder { text-align: center; color: #52697b; }
.task-delete { display: inline-flex; align-items: center; gap: 4px; padding: 5px 7px; border: 1px solid rgba(255, 86, 102, .35); border-radius: 5px; color: #ff7180; background: rgba(255, 70, 88, .08); font: inherit; font-size: 9px; cursor: pointer; white-space: nowrap; }.task-delete:hover { border-color: #ff5e70; background: rgba(255, 70, 88, .16); }
</style>
