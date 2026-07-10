import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import test from 'node:test'

const dashboardPath = new URL('../src/views/DashboardView.vue', import.meta.url)

test('查看日历按钮会打开可关闭的完整日历弹窗', async () => {
  const source = await readFile(dashboardPath, 'utf8')

  assert.match(source, /@click="openCalendar"[^>]*>\s*<CalendarDays[^>]*\/>\s*查看日历/)
  assert.match(source, /v-if="showCalendar"[^>]*class="modal-backdrop"/)
  assert.match(source, /role="dialog"/)
  assert.match(source, /aria-modal="true"/)
  assert.match(source, /@click\.self="closeCalendar"/)
})

test('dashboard rolls up video and image plays from collected work rows without wrapping stat cards', async () => {
  const source = await readFile(dashboardPath, 'utf8')

  assert.match(source, /Image as ImageIcon/)
  assert.match(source, /statIcons = \[UsersRound, TrendingUp, Play, ImageIcon, Heart, MessageCircle, Video\]/)
  assert.match(source, /item\.video_plays/)
  assert.match(source, /item\.image_plays/)
  assert.match(source, /grid-template-columns:\s*repeat\(7,\s*minmax\(0,\s*1fr\)\)/)
})

test('完整日历提供月份切换、回到今天和指定日期任务入口', async () => {
  const source = await readFile(dashboardPath, 'utf8')

  assert.match(source, /@click="changeCalendarMonth\(-1\)"/)
  assert.match(source, /@click="goToToday"/)
  assert.match(source, /@click="changeCalendarMonth\(1\)"/)
  assert.match(source, /v-for="day in calendarDays"/)
  assert.match(source, /selectedDayTasks/)
  assert.match(source, /to="\/tasks"/)
})

test('仪表盘提供可搜索和按平台筛选的单账号选择器', async () => {
  const source = await readFile(dashboardPath, 'utf8')

  assert.match(source, /class="dashboard-scope"/)
  assert.match(source, /v-model="accountSearch"/)
  assert.match(source, /v-model="accountPlatform"/)
  assert.match(source, /v-for="account in filteredAccounts"/)
  assert.match(source, /@click="selectAccount\(account\.id\)"/)
  assert.match(source, /@click="selectAccount\(''\)"/)
})

test('选择账号后仪表盘和完整日历都使用该账号范围', async () => {
  const source = await readFile(dashboardPath, 'utf8')

  assert.match(source, /account_id=\$\{encodeURIComponent\(selectedAccountId\.value\)\}/)
  assert.match(source, /calendarScopedTasks/)
  assert.match(source, /scopedRecentTasks/)
})
