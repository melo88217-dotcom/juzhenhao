import type { JobStatus, Platform } from './types'

export const platformMeta: Record<Platform, { name: string; short: string; color: string }> = {
  douyin: { name: '抖音', short: '抖', color: '#37d7df' },
  wechat_channels: { name: '视频号', short: '视', color: '#f2b439' },
  xiaohongshu: { name: '小红书', short: '红', color: '#ff5964' },
  kuaishou: { name: '快手', short: '快', color: '#ff7a2f' },
}

export const statusMeta: Record<JobStatus, { name: string; tone: string }> = {
  pending: { name: '待执行', tone: 'muted' },
  running: { name: '执行中', tone: 'info' },
  waiting_confirmation: { name: '待确认', tone: 'warning' },
  published: { name: '已发布', tone: 'success' },
  partial_success: { name: '部分成功', tone: 'warning' },
  failed: { name: '失败', tone: 'danger' },
  cancelled: { name: '已取消', tone: 'muted' },
}

export function compactNumber(value: number | null | undefined): string {
  if (value === null || value === undefined) return '暂无数据'
  if (value >= 100_000_000) return `${(value / 100_000_000).toFixed(2)}亿`
  if (value >= 10_000) return `${(value / 10_000).toFixed(value >= 100_000 ? 1 : 2)}万`
  return new Intl.NumberFormat('zh-CN').format(value)
}

export function formatDate(value: string | null | undefined, withTime = true): string {
  if (!value) return '—'
  // API stores legacy timestamps as UTC-naive datetimes. Treat only values
  // without an explicit offset as UTC; never add an offset twice.
  const normalized = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : `${value}Z`
  const date = new Date(normalized)
  return new Intl.DateTimeFormat('zh-CN', withTime
    ? { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }
    : { year: 'numeric', month: '2-digit', day: '2-digit' }).format(date)
}

export function fileSize(value: number): string {
  if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(2)} GB`
  return `${(value / 1024 ** 2).toFixed(1)} MB`
}
