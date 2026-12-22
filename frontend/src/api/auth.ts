/**
 * 账号接口适配：注册、登录、退出与当前用户查询。
 * 身份凭据只通过后端下发的 HttpOnly Cookie 传递，前端不保存 token。
 */

import { ApiError, request } from './http'

export interface AuthUser {
  id: string
  username: string
  email: string | null
  createdAt: string
}

/** 注册或登录时认领到账号的匿名历史数据条数 */
export interface ClaimedCounts {
  todos: number
  growth_cards: number
  decisions: number
}

interface AuthUserDto {
  id: string
  username: string
  email: string | null
  created_at: string
}

interface AuthSessionDto {
  user: AuthUserDto
  claimed?: ClaimedCounts
}

function toAuthUser(dto: AuthUserDto): AuthUser {
  return {
    id: dto.id,
    username: dto.username,
    email: dto.email,
    createdAt: dto.created_at,
  }
}

/** 读取当前登录用户；未登录返回 null，不触发跳转 */
export async function fetchCurrentUser(): Promise<AuthUser | null> {
  try {
    const { data } = await request<{ user: AuthUserDto }>('/auth/me', {
      skipAuthRedirect: true,
    })
    return toAuthUser(data.user)
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null
    throw error
  }
}

/** 注册并登录；成功后当前匿名会话下的历史数据会被认领到新账号 */
export async function register(input: {
  username: string
  email?: string
  password: string
}): Promise<{ user: AuthUser; claimed: ClaimedCounts | null }> {
  const { data } = await request<AuthSessionDto>('/auth/register', {
    method: 'POST',
    body: {
      username: input.username,
      email: input.email && input.email.trim() ? input.email.trim() : null,
      password: input.password,
    },
  })
  return { user: toAuthUser(data.user), claimed: data.claimed ?? null }
}

/** 登录；identifier 可填用户名或邮箱 */
export async function login(input: {
  identifier: string
  password: string
}): Promise<{ user: AuthUser; claimed: ClaimedCounts | null }> {
  const { data } = await request<AuthSessionDto>('/auth/login', {
    method: 'POST',
    body: { identifier: input.identifier, password: input.password },
  })
  return { user: toAuthUser(data.user), claimed: data.claimed ?? null }
}

/** 退出登录：只解绑账号，历史数据仍保留在账号下 */
export async function logout(): Promise<void> {
  await request<{ logged_out: boolean }>('/auth/logout', { method: 'POST' })
}
