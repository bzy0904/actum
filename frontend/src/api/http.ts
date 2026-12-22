/**
 * 统一 API 请求封装：只走同源 /api/v1，携带匿名会话 Cookie。
 * 响应遵循后端统一结构 { success, data, error, request_id }。
 */

export const BASE_PATH = '/api/v1'

/** 后端判定未登录时广播，由应用外壳统一跳转登录页 */
export const AUTH_REQUIRED_EVENT = 'shinian:auth-required'

export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly details: unknown

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: unknown
  headers?: Record<string, string>
  /** 探测登录态等请求需要静默处理 401，不触发跳转 */
  skipAuthRedirect?: boolean
}

export interface ApiResult<T> {
  data: T
  etag: string | null
}

export async function request<T>(path: string, options: RequestOptions = {}): Promise<ApiResult<T>> {
  const headers: Record<string, string> = { ...options.headers }
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
  }

  let response: Response
  try {
    response = await fetch(`${BASE_PATH}${path}`, {
      method: options.method ?? 'GET',
      credentials: 'include',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    })
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', '网络连接失败，请稍后重试')
  }

  let payload: {
    success?: boolean
    data?: unknown
    error?: { code?: string; message?: string; details?: unknown } | null
  } | null = null
  try {
    payload = await response.json()
  } catch {
    payload = null
  }

  if (!response.ok || !payload?.success) {
    const code = payload?.error?.code ?? 'UNKNOWN_ERROR'
    if (!options.skipAuthRedirect && response.status === 401 && code === 'AUTH_REQUIRED') {
      window.dispatchEvent(new CustomEvent(AUTH_REQUIRED_EVENT))
    }
    throw new ApiError(
      response.status,
      code,
      payload?.error?.message ?? '请求没有成功，请稍后重试',
      payload?.error?.details,
    )
  }

  return { data: payload.data as T, etag: response.headers.get('ETag') }
}

export function toErrorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : '请求没有成功，请稍后重试'
}
