import assert from 'node:assert/strict'
import { after, before, beforeEach, test } from 'node:test'
import { createServer, type ViteDevServer } from 'vite'

/** 行动编辑：请求契约、最新版本替换，以及失败时保留原记录。 */

let server: ViteDevServer
let auth: any
let store: any

function todoDto(overrides: Record<string, unknown> = {}) {
  return {
    id: 'todo-1',
    source_type: 'deep',
    title: '原标题',
    goal: '原目标',
    next_action: '原下一步',
    due_date: null,
    status: 'doing',
    stage_goal: { label: '阶段一', completed: 1, total: 3 },
    status_note: null,
    version: 2,
    created_at: '2026-12-19T00:00:00',
    updated_at: '2026-12-19T00:00:00',
    completed_at: null,
    expires_at: '2027-01-19T00:00:00',
    ...overrides,
  }
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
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

beforeEach(async () => {
  auth.user.value = { id: 'reset-user', username: 'reset', email: null, createdAt: '' }
  auth.user.value = { id: 'user-a', username: 'a', email: null, createdAt: '' }
  globalThis.fetch = (async () =>
    jsonResponse({ success: true, data: { items: [todoDto()] } })) as typeof fetch
  await store.loadTodos()
})

after(async () => {
  await server.close()
})

test('编辑发送四个基本字段和 If-Match，成功后替换列表项', async () => {
  let requestMethod = ''
  let requestVersion = ''
  let requestBody: Record<string, unknown> = {}
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    requestMethod = init?.method ?? ''
    requestVersion = (init?.headers as Record<string, string>)['If-Match']
    requestBody = JSON.parse(String(init?.body))
    return jsonResponse({
      success: true,
      data: todoDto({
        title: '新标题',
        goal: '新目标',
        next_action: '新下一步',
        due_date: '2027-01-20',
        version: 3,
      }),
    })
  }) as typeof fetch

  const updated = await store.updateTodo('todo-1', {
    title: '新标题',
    goal: '新目标',
    nextAction: '新下一步',
    dueDate: '2027-01-20',
  })

  assert.equal(requestMethod, 'PATCH')
  assert.equal(requestVersion, '"2"')
  assert.deepEqual(requestBody, {
    title: '新标题',
    goal: '新目标',
    next_action: '新下一步',
    due_date: '2027-01-20',
  })
  assert.equal(store.todos.value.length, 1)
  assert.equal(store.todos.value[0].title, '新标题')
  assert.equal(store.todos.value[0].version, 3)
  assert.equal(store.todos.value[0].dueDateRaw, '2027-01-20')
  assert.equal(store.todos.value[0].dueDate, '1 月 20 日')
  assert.equal(store.todos.value[0].status, 'doing')
  assert.deepEqual(store.todos.value[0].stageGoal, { label: '阶段一', completed: 1, total: 3 })
  assert.equal(updated.title, '新标题')
})

test('版本冲突时抛出错误并保留原列表记录', async () => {
  globalThis.fetch = (async () =>
    jsonResponse(
      {
        success: false,
        data: null,
        error: { code: 'VERSION_CONFLICT', message: '资源已被其他请求修改' },
      },
      409,
    )) as typeof fetch

  await assert.rejects(
    store.updateTodo('todo-1', {
      title: '不应覆盖',
      goal: '不应覆盖',
      nextAction: '不应覆盖',
      dueDate: null,
    }),
    (err: any) => err.code === 'VERSION_CONFLICT',
  )

  assert.equal(store.todos.value[0].title, '原标题')
  assert.equal(store.todos.value[0].goal, '原目标')
  assert.equal(store.todos.value[0].version, 2)
})
