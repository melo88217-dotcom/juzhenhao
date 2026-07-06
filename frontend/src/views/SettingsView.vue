<script setup lang="ts">
import { Clock3, Database, HardDrive, KeyRound, Plus, Save, ShieldCheck, Trash2, X } from '@lucide/vue'
import { onMounted, ref } from 'vue'

import { apiFetch, getStoredUser } from '../api'
import PageHeading from '../components/PageHeading.vue'
import Panel from '../components/Panel.vue'
import { formatDate } from '../utils'
import type { CollectionSchedule } from '../types'

interface Audit { id: string; action: string; resource_type: string; resource_id: string | null; detail: Record<string, unknown>; ip_address: string | null; created_at: string }
interface SystemUser { id: string; username: string; display_name: string; role: 'super_admin' | 'manager' | 'operator' | 'viewer' }
const audit = ref<Audit[]>([])
const users = ref<SystemUser[]>([])
const error = ref('')
const currentUser = getStoredUser()
const showUser = ref(false)
const userForm = ref({ username: '', password: '', display_name: '', role: 'operator' })
const roleNames = { super_admin: '超级管理员', manager: '运营主管', operator: '运营人员', viewer: '只读查看' }
const schedule = ref<CollectionSchedule | null>(null)
const savingSchedule = ref(false)
const scheduleMessage = ref('')

onMounted(async () => {
  try {
    schedule.value = await apiFetch<CollectionSchedule>('/settings/collection-schedule')
    if (currentUser?.role === 'super_admin' || currentUser?.role === 'manager') {
      ;[audit.value, users.value] = await Promise.all([apiFetch<Audit[]>('/audit?limit=50'), apiFetch<SystemUser[]>('/users')])
    }
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '加载系统设置失败' }
})

async function createUser() {
  try {
    const created = await apiFetch<SystemUser>('/users', { method: 'POST', body: JSON.stringify(userForm.value) })
    users.value.push(created); showUser.value = false
    userForm.value = { username: '', password: '', display_name: '', role: 'operator' }
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '创建用户失败' }
}

function addTime() {
  if (!schedule.value || schedule.value.times.length >= 8) return
  const candidate = schedule.value.times.includes('12:00') ? '18:00' : '12:00'
  schedule.value.times = [...schedule.value.times, candidate].sort()
}

function removeTime(index: number) {
  if (!schedule.value || schedule.value.times.length <= 1) return
  schedule.value.times = schedule.value.times.filter((_, itemIndex) => itemIndex !== index)
}

async function saveSchedule() {
  if (!schedule.value) return
  savingSchedule.value = true; error.value = ''; scheduleMessage.value = ''
  try {
    schedule.value = await apiFetch<CollectionSchedule>('/settings/collection-schedule', {
      method: 'PUT',
      body: JSON.stringify({ enabled: schedule.value.enabled, timezone: schedule.value.timezone, times: schedule.value.times }),
    })
    scheduleMessage.value = '采集计划已保存并立即生效'
  } catch (reason) { error.value = reason instanceof Error ? reason.message : '采集计划保存失败' }
  finally { savingSchedule.value = false }
}
</script>

<template>
  <PageHeading title="系统设置" description="局域网部署、安全策略、角色权限与操作审计">
    <button v-if="currentUser?.role === 'super_admin'" class="button primary" @click="showUser = true"><Plus :size="14" /> 添加成员</button>
  </PageHeading>
  <div v-if="error" class="error-banner">{{ error }}</div>
  <div v-if="scheduleMessage" class="success-banner">{{ scheduleMessage }}</div>
  <section class="settings-grid">
    <Panel title="安全与存储" subtitle="首版采用公司局域网私有部署"><div class="setting-cards"><article><ShieldCheck :size="22" /><div><strong>平台密码不入库</strong><span>账号通过执行终端扫码登录，服务端仅保存业务数据。</span></div></article><article><KeyRound :size="22" /><div><strong>会话留在运营电脑</strong><span>浏览器用户目录按账号隔离，由 Windows 权限保护。</span></div></article><article><HardDrive :size="22" /><div><strong>素材本地存储</strong><span>当前使用本地挂载目录，可切换至公司 NAS。</span></div></article><article><Database :size="22" /><div><strong>每日数据快照</strong><span>保留标准化指标和平台原始采集结果。</span></div></article></div></Panel>
    <Panel title="角色权限" subtitle="最小权限原则"><div class="role-list"><div><strong>超级管理员</strong><span>系统配置、执行端注册、全部运营权限</span></div><div><strong>运营主管</strong><span>账号、素材、发布、数据和审计查看</span></div><div><strong>运营人员</strong><span>素材、任务创建、人工发布确认</span></div><div><strong>只读查看</strong><span>仪表盘、账号与视频数据查看</span></div></div></Panel>
  </section>
  <Panel v-if="schedule" class="schedule-panel" title="数据采集计划" subtitle="自动采集为主，账号页可随时手动补采">
    <div class="schedule-layout">
      <label class="schedule-switch"><input v-model="schedule.enabled" type="checkbox" :disabled="currentUser?.role !== 'super_admin'" /><span><strong>启用自动采集</strong><small>{{ schedule.enabled ? '调度器会按下列时间创建采集任务' : '已关闭，仅保留手动补采' }}</small></span></label>
      <div class="field"><label>业务时区</label><select v-model="schedule.timezone" class="select" :disabled="currentUser?.role !== 'super_admin'"><option value="Asia/Shanghai">中国标准时间（Asia/Shanghai）</option><option value="UTC">UTC</option></select></div>
      <div class="schedule-times"><div class="schedule-times-header"><span><strong>每日采集时间</strong><small>支持分钟，最多 8 个时间点</small></span><button v-if="currentUser?.role === 'super_admin'" class="button small" :disabled="schedule.times.length >= 8" @click="addTime"><Plus :size="12" /> 添加时间</button></div><div class="time-list"><label v-for="(_, index) in schedule.times" :key="index"><Clock3 :size="14" /><input v-model="schedule.times[index]" class="input" type="time" :disabled="currentUser?.role !== 'super_admin'" /><button v-if="currentUser?.role === 'super_admin'" class="icon-button" :disabled="schedule.times.length <= 1" aria-label="删除时间" @click="removeTime(index)"><Trash2 :size="13" /></button></label></div></div>
      <div class="schedule-summary"><Clock3 :size="20" /><span><strong>下一次执行</strong><small>{{ schedule.enabled ? formatDate(schedule.next_run_at) : '自动采集已关闭' }}</small></span><button v-if="currentUser?.role === 'super_admin'" class="button primary" :disabled="savingSchedule" @click="saveSchedule"><Save :size="13" />{{ savingSchedule ? '保存中…' : '保存计划' }}</button></div>
    </div>
  </Panel>
  <Panel class="members-panel" title="团队成员" :subtitle="`共 ${users.length} 个后台用户`" flush>
    <div v-if="!users.length" class="empty-state"><ShieldCheck :size="28" /><strong>当前角色无成员查看权限</strong></div>
    <div v-else class="table-wrap"><table class="data-table"><thead><tr><th>成员</th><th>用户名</th><th>角色</th><th>权限范围</th></tr></thead><tbody><tr v-for="member in users" :key="member.id"><td><span class="table-title">{{ member.display_name }}</span></td><td>{{ member.username }}</td><td><span class="tag">{{ roleNames[member.role] }}</span></td><td>{{ member.role === 'super_admin' ? '全部权限' : member.role === 'manager' ? '账号、发布、数据与审计' : member.role === 'operator' ? '素材、发布和任务确认' : '只读数据' }}</td></tr></tbody></table></div>
  </Panel>
  <Panel class="audit-panel" title="审计日志" subtitle="登录、同步、素材、发布和执行端操作全部留痕" flush><div v-if="!audit.length" class="empty-state"><ShieldCheck :size="30" /><strong>暂无可查看的审计记录</strong></div><div v-else class="table-wrap"><table class="data-table"><thead><tr><th>时间</th><th>操作</th><th>资源</th><th>资源ID</th><th>来源IP</th></tr></thead><tbody><tr v-for="item in audit" :key="item.id"><td>{{ formatDate(item.created_at) }}</td><td><span class="table-title">{{ item.action }}</span></td><td>{{ item.resource_type }}</td><td>{{ item.resource_id?.slice(0, 12) || '—' }}</td><td>{{ item.ip_address || '—' }}</td></tr></tbody></table></div></Panel>
  <div v-if="showUser" class="modal-backdrop" @click.self="showUser = false"><section class="modal"><header class="modal-header"><h2>添加后台成员</h2><button class="icon-button" @click="showUser = false"><X :size="18" /></button></header><div class="modal-body form-grid"><div class="field"><label>姓名</label><input v-model="userForm.display_name" class="input" /></div><div class="field"><label>用户名</label><input v-model="userForm.username" class="input" autocomplete="off" /></div><div class="field"><label>角色</label><select v-model="userForm.role" class="select"><option value="manager">运营主管</option><option value="operator">运营人员</option><option value="viewer">只读查看</option></select></div><div class="field"><label>初始密码</label><input v-model="userForm.password" type="password" class="input" autocomplete="new-password" placeholder="至少10位" /></div></div><footer class="modal-footer"><button class="button" @click="showUser = false">取消</button><button class="button primary" :disabled="!userForm.display_name || !userForm.username || userForm.password.length < 10" @click="createUser">创建成员</button></footer></section></div>
</template>

<style scoped>
.settings-grid { display: grid; grid-template-columns: 1.5fr .8fr; gap: 10px; }.setting-cards { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }.setting-cards article { display: flex; align-items: flex-start; gap: 10px; min-height: 74px; padding: 11px; border: 1px solid var(--border); border-radius: 8px; color: #3b99df; background: rgba(8,24,38,.52); }.setting-cards article div { display: grid; gap: 6px; }.setting-cards strong, .role-list strong { color: #cad7e2; font-size: 10px; }.setting-cards span, .role-list span { color: #687e91; font-size: 8.5px; line-height: 1.55; }.role-list { display: grid; gap: 6px; }.role-list div { display: grid; gap: 4px; padding: 9px 10px; border-left: 2px solid #2a75ad; background: #0d263b; }.members-panel, .audit-panel, .schedule-panel { margin-top: 10px; }.schedule-layout { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }.schedule-switch { display: flex; align-items: center; gap: 10px; padding: 10px; border: 1px solid var(--border); border-radius: 8px; }.schedule-switch input { width: 18px; height: 18px; accent-color: var(--primary); }.schedule-switch span, .schedule-times-header span, .schedule-summary span { display: grid; gap: 4px; }.schedule-switch strong, .schedule-times-header strong, .schedule-summary strong { font-size: 10px; }.schedule-switch small, .schedule-times-header small, .schedule-summary small { color: var(--muted); font-size: 8px; }.schedule-times { grid-column: 1 / -1; }.schedule-times-header, .schedule-summary { display: flex; align-items: center; justify-content: space-between; gap: 10px; }.time-list { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }.time-list label { display: flex; align-items: center; gap: 6px; padding: 5px 7px; border: 1px solid var(--border); border-radius: 7px; color: #6eb6ed; background: #0a2032; }.time-list .input { width: 105px; }.schedule-summary { grid-column: 1 / -1; padding: 11px; border-left: 2px solid var(--primary); background: rgba(37, 131, 239, .08); }.schedule-summary > svg { margin-right: 2px; color: #69b7ff; }.schedule-summary span { margin-right: auto; }
</style>
