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

test('完整日历提供月份切换、回到今天和指定日期任务入口', async () => {
  const source = await readFile(dashboardPath, 'utf8')

  assert.match(source, /@click="changeCalendarMonth\(-1\)"/)
  assert.match(source, /@click="goToToday"/)
  assert.match(source, /@click="changeCalendarMonth\(1\)"/)
  assert.match(source, /v-for="day in calendarDays"/)
  assert.match(source, /selectedDayTasks/)
  assert.match(source, /to="\/tasks"/)
})
