import type { User } from './types'

const baseUrl = import.meta.env.VITE_API_BASE_URL || '/api'
const REQUEST_TIMEOUT_MS = 10_000
const READ_RETRY_COUNT = 1
let redirectingToLogin = false

class ApiRequestError extends Error {
  constructor(message: string, public status = 0) { super(message) }
}

const fieldLabels: Record<string, string> = {
  platform: '平台',
  handle: '平台账号标识',
  display_name: '账号名称',
  group_name: '账号分组',
  project_name: '所属项目',
  owner_name: '负责人',
  executor_id: '执行终端',
}

function formatApiError(detail: unknown, fallback: string) {
  if (typeof detail === 'string' && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const messages = detail.flatMap((issue) => {
      if (!issue || typeof issue !== 'object') return []
      const { loc, msg } = issue as { loc?: unknown[]; msg?: unknown }
      if (typeof msg !== 'string' || !msg.trim()) return []
      const field = Array.isArray(loc) ? loc.at(-1) : undefined
      const label = typeof field === 'string' ? fieldLabels[field] || field : ''
      return [label ? `${label}：${msg}` : msg]
    })
    if (messages.length) return messages.join('；')
  }
  return fallback
}

const wait = (milliseconds: number) => new Promise(resolve => window.setTimeout(resolve, milliseconds))

export function getToken() {
  return localStorage.getItem('zhiyamedia_token')
}

export function getStoredUser(): User | null {
  const value = localStorage.getItem('zhiyamedia_user')
  return value ? JSON.parse(value) as User : null
}

export async function login(username: string, password: string) {
  const form = new URLSearchParams({ username, password })
  const response = await fetch(`${baseUrl}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: form,
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({})) as { detail?: unknown }
    throw new Error(formatApiError(payload.detail, '登录失败'))
  }
  const payload = await response.json()
  localStorage.setItem('zhiyamedia_token', payload.access_token)
  localStorage.setItem('zhiyamedia_user', JSON.stringify(payload.user))
  return payload
}

export function logout() {
  localStorage.removeItem('zhiyamedia_token')
  localStorage.removeItem('zhiyamedia_user')
  if (window.location.pathname !== '/login' && !redirectingToLogin) {
    redirectingToLogin = true
    window.location.assign('/login')
  }
}

async function requestOnce<T>(path: string, init: RequestInit): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const controller = new AbortController()
  const abortFromCaller = () => controller.abort()
  init.signal?.addEventListener('abort', abortFromCaller, { once: true })
  const timeout = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS)
  let response: Response
  try {
    response = await fetch(`${baseUrl}${path}`, { ...init, headers, signal: controller.signal })
  } catch (reason) {
    if (controller.signal.aborted && !init.signal?.aborted) {
      throw new ApiRequestError('请求超时，后端暂时没有响应，请稍后重试')
    }
    if (init.signal?.aborted) throw reason
    throw new ApiRequestError('无法连接服务器，请检查项目是否仍在运行')
  } finally {
    window.clearTimeout(timeout)
    init.signal?.removeEventListener('abort', abortFromCaller)
  }
  if (response.status === 401) {
    logout()
    throw new ApiRequestError('登录已失效', 401)
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({})) as { detail?: unknown }
    throw new ApiRequestError(formatApiError(payload.detail, `请求失败 (${response.status})`), response.status)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase()
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await requestOnce<T>(path, init)
    } catch (reason) {
      const retryable = reason instanceof ApiRequestError && (reason.status === 0 || reason.status >= 500)
      if (method === 'GET' && retryable && attempt < READ_RETRY_COUNT) {
        await wait(400)
        continue
      }
      throw reason
    }
  }
}

export function authenticatedDownload(path: string, filename: string) {
  fetch(`${baseUrl}${path}`, { headers: { Authorization: `Bearer ${getToken()}` } })
    .then((response) => {
      if (!response.ok) throw new Error('导出失败')
      return response.blob()
    })
    .then((blob) => {
      const url = URL.createObjectURL(blob)
      const anchor = document.createElement('a')
      anchor.href = url
      anchor.download = filename
      anchor.click()
      URL.revokeObjectURL(url)
    })
}
