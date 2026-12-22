import assert from 'node:assert/strict'
import { after, before, beforeEach, test } from 'node:test'
import { createServer, type ViteDevServer } from 'vite'

/** 账号隔离：模块级 Todo 缓存在退出、切换账号、401 清理及请求竞态下的行为。 */

let server: ViteDevServer
let auth: any
let store: any

function authUser(id: string) {
  return { id, username: id, email: null, createdAt: '2026-12-19T00:00:00' }
}

function authUserDto(id: string) {
  return { id, username: id, email: null, created_at: '2026-12-19T00:00:00' }
}

function todoDto(id: string) {
  return {
    id,
    source_type: 'deep',
    title: id,
    goal: `${id} goal`,
    next_action: `${id} next`,
    due_date: null,
    status: 'todo',
    stage_goal: null,
    status_note: null,
    version: 0,
    created_at: '2026-12-19T00:00:00',
    updated_at: '2026-12-19T00:00:00',
    completed_at: null,
    expires_at: '2027-01-19T00:00:00',
  }
}

function progressDto(id: string, todoId: string) {
  return {
    id,
    todo_id: todoId,
    summary: id,
    obstacle: null,
    next_step: null,
    occurred_at: '2026-12-19T00:00:00',
    created_at: '2026-12-19T00:00:00',
    expires_at: '2027-01-19T00:00:00',
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function success(data: unknown): Response {
  return jsonResponse({ success: true, data })
}

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((res) => {
    resolve = res
  })
  return { promise, resolve }
}

before(async () => {
  server = await createServer({
    configFile: false,
    root: process.cwd(),
    appType: 'custom',
    logLevel: 'silent',
    server: { middlewareMode: true, hmr: false },
  })
  const authModule = await server.ssrLoadModule('/src/composables/useAuth.ts')
  const storeModule = await server.ssrLoadModule('/src/composables/useTodoStore.ts')
  auth = authModule.useAuth()
  store = storeModule.useTodoStore()
})

beforeEach(() => {
  // 强制经过两次身份变化，清空上一项测试可能留下的模块级状态。
  auth.user.value = authUser('reset-user')
  auth.user.value = null
  auth.loaded.value = true
  auth.error.value = null
})

after(async () => {
  await server.close()
})

test('A 用户退出后，行动和进展缓存立即清空', async () => {
  auth.user.value = authUser('user-a')
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (init?.method === 'POST' && url === '/api/v1/auth/logout') {
      return success({ logged_out: true })
    }
    if (url === '/api/v1/todos/todo-a/progress') {
      return success({ items: [progressDto('progress-a', 'todo-a')] })
    }
    if (url === '/api/v1/todos') return success({ items: [todoDto('todo-a')] })
    throw new Error(`unexpected request: ${init?.method ?? 'GET'} ${url}`)
  }) as typeof fetch

  await store.loadTodos()
  await store.loadProgress('todo-a')
  assert.equal(store.todos.value.length, 1)
  assert.equal(store.progressByTodo.value['todo-a'].length, 1)

  await auth.logout()

  assert.equal(auth.user.value, null)
  assert.deepEqual(store.todos.value, [])
  assert.deepEqual(store.progressByTodo.value, {})
  assert.deepEqual(store.progressStateByTodo.value, {})
})

test('快速退出 A 并登录 B 时，A 的慢列表响应不能覆盖 B', { timeout: 5000 }, async () => {
  auth.user.value = authUser('user-a')
  const listA = deferred<Response>()
  const listB = deferred<Response>()

  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (init?.method === 'POST' && url === '/api/v1/auth/logout') {
      return success({ logged_out: true })
    }
    if (init?.method === 'POST' && url === '/api/v1/auth/login') {
      return success({ user: authUserDto('user-b'), claimed: null })
    }
    if (url === '/api/v1/todos') {
      return auth.user.value?.id === 'user-b' ? listB.promise : listA.promise
    }
    throw new Error(`unexpected request: ${init?.method ?? 'GET'} ${url}`)
  }) as typeof fetch

  const requestA = store.loadTodos()
  await auth.logout()
  await auth.login('user-b', 'test-only-password')
  const requestB = store.loadTodos()

  listB.resolve(success({ items: [todoDto('todo-b')] }))
  await requestB
  assert.deepEqual(store.todos.value.map((todo: { id: string }) => todo.id), ['todo-b'])

  listA.resolve(success({ items: [todoDto('todo-a')] }))
  await requestA
  assert.deepEqual(store.todos.value.map((todo: { id: string }) => todo.id), ['todo-b'])
  assert.equal(store.loading.value, false)
})

test('切换账号后，旧进展响应和同 todoId 的在途标记都不会污染新账号', { timeout: 5000 }, async () => {
  auth.user.value = authUser('user-a')
  const progressA = deferred<Response>()
  const progressB = deferred<Response>()

  globalThis.fetch = ((input: RequestInfo | URL) => {
    assert.equal(String(input), '/api/v1/todos/shared-todo/progress')
    return auth.user.value?.id === 'user-b' ? progressB.promise : progressA.promise
  }) as typeof fetch

  const requestA = store.loadProgress('shared-todo')
  auth.user.value = authUser('user-b')
  const requestB = store.loadProgress('shared-todo')

  progressB.resolve(success({ items: [progressDto('progress-b', 'shared-todo')] }))
  await requestB
  assert.equal(store.progressByTodo.value['shared-todo'][0].summary, 'progress-b')

  progressA.resolve(success({ items: [progressDto('progress-a', 'shared-todo')] }))
  await requestA
  assert.equal(store.progressByTodo.value['shared-todo'].length, 1)
  assert.equal(store.progressByTodo.value['shared-todo'][0].summary, 'progress-b')
  assert.deepEqual(store.progressStateByTodo.value['shared-todo'], {
    loading: false,
    loaded: true,
    error: null,
  })
})

test('认证失效时调用 auth.clear 会清理旧账号缓存', async () => {
  auth.user.value = authUser('user-a')
  globalThis.fetch = (async () => success({ items: [todoDto('todo-a')] })) as typeof fetch
  await store.loadTodos()

  // App.vue 收到 AUTH_REQUIRED_EVENT 后调用的就是这个方法。
  auth.clear()

  assert.deepEqual(store.todos.value, [])
  assert.deepEqual(store.progressByTodo.value, {})
})

test('刷新恢复同一账号不会清空已有行动缓存', async () => {
  auth.user.value = authUser('user-a')
  globalThis.fetch = (async (input: RequestInfo | URL) => {
    const url = String(input)
    if (url === '/api/v1/auth/me') return success({ user: authUserDto('user-a') })
    if (url === '/api/v1/todos') return success({ items: [todoDto('todo-a')] })
    throw new Error(`unexpected request: ${url}`)
  }) as typeof fetch
  await store.loadTodos()

  auth.loaded.value = false
  await auth.restore()

  assert.equal(auth.user.value.id, 'user-a')
  assert.deepEqual(store.todos.value.map((todo: { id: string }) => todo.id), ['todo-a'])
})
