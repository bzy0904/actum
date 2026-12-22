import { computed, ref } from 'vue'
import { toErrorMessage } from '../api/http'
import {
  fetchCurrentUser,
  login as loginApi,
  logout as logoutApi,
  register as registerApi,
  type AuthUser,
  type ClaimedCounts,
} from '../api/auth'

/**
 * 账号状态（模块级单例）。
 *
 * 登录态只由后端 Cookie 决定：刷新页面时通过 /auth/me 恢复，
 * 前端不保存任何 token 或密码。
 */
const user = ref<AuthUser | null>(null)
const loaded = ref(false)
const submitting = ref(false)
const error = ref<string | null>(null)

let restorePromise: Promise<void> | null = null

export function useAuth() {
  const isAuthenticated = computed(() => user.value !== null)

  /** 恢复登录态；并发调用复用同一次请求 */
  async function restore(): Promise<void> {
    if (loaded.value) return
    if (restorePromise) return restorePromise
    restorePromise = (async () => {
      try {
        user.value = await fetchCurrentUser()
      } catch {
        user.value = null
      } finally {
        loaded.value = true
        restorePromise = null
      }
    })()
    return restorePromise
  }

  async function login(identifier: string, password: string): Promise<ClaimedCounts | null> {
    submitting.value = true
    error.value = null
    try {
      const result = await loginApi({ identifier, password })
      user.value = result.user
      loaded.value = true
      return result.claimed
    } catch (err) {
      error.value = toErrorMessage(err)
      throw err
    } finally {
      submitting.value = false
    }
  }

  async function register(input: {
    username: string
    email?: string
    password: string
  }): Promise<ClaimedCounts | null> {
    submitting.value = true
    error.value = null
    try {
      const result = await registerApi(input)
      user.value = result.user
      loaded.value = true
      return result.claimed
    } catch (err) {
      error.value = toErrorMessage(err)
      throw err
    } finally {
      submitting.value = false
    }
  }

  async function logout(): Promise<void> {
    submitting.value = true
    error.value = null
    try {
      await logoutApi()
      user.value = null
      loaded.value = true
    } catch (err) {
      error.value = toErrorMessage(err)
      throw err
    } finally {
      submitting.value = false
    }
  }

  /** 后端判定未登录时清空本地状态 */
  function clear(): void {
    user.value = null
    loaded.value = true
  }

  return {
    user,
    isAuthenticated,
    loaded,
    submitting,
    error,
    restore,
    login,
    register,
    logout,
    clear,
  }
}
