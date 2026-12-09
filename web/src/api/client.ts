// @contributor QiHao
import { t } from '../i18n/messages'
import { serviceMessage } from '../i18n/errors'

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message)
  }
}

export function errorText(error: unknown) {
  return error instanceof ApiError ? serviceMessage(error.code, error.message) : t('连接失败，请检查网络后重试。')
}

export async function request(path: string, options: RequestInit = {}) {
  const response = await fetch('/api/v1' + path, {
    ...options, credentials: 'same-origin', cache: 'no-store',
  })
  if (response.ok) return response
  const body = await response.json().catch(() => null)
  const code = body?.error?.code ?? ''
  if (response.status === 401 && code === 'AUTH_REQUIRED' && (path !== '/auth/me' || options.method === 'DELETE') && !options.signal?.aborted) {
    window.dispatchEvent(new Event('session-expired'))
  }
  throw new ApiError(response.status, code, body?.error?.message ?? '请求未完成，请稍后重试。')
}

export function jsonPost(body: unknown, signal?: AbortSignal): RequestInit {
  return { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal }
}
