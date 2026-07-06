import type { User } from './types'

const baseUrl = import.meta.env.VITE_API_BASE_URL || '/api'
let redirectingToLogin = false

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
  if (!response.ok) throw new Error((await response.json()).detail || '登录失败')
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

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = getToken()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json')
  const response = await fetch(`${baseUrl}${path}`, { ...init, headers })
  if (response.status === 401) {
    logout()
    throw new Error('登录已失效')
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    throw new Error(payload.detail || `请求失败 (${response.status})`)
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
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
