import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { createServer, type ViteDevServer } from 'vite'

/**
 * 删除行动的 store 行为：
 * 接口成功后才从列表移除；失败时保留原记录。
 * 用 Vite SSR 加载模块，避免为测试引入新的依赖或测试框架。
 */

let server: ViteDevServer

const todoDto = {
  id: 'todo-a',
  source_type: 'deep',
  title: '先放进清单观察三天',
  goal: '想买一台相机',
  next_action: '三天内不下单，只记录想买的次数',
  due_date: null,
  status: 'todo',
  stage_goal: null,
  status_note: null,
  version: 0,
  created_at: '2026-12-18T00:00:00',
  updated_at: '2026-12-18T00:00:00',
  completed_at: null,
  expires_at: '2027-01-18T00:00:00',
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
})

after(async () => {
  await server.close()
})

test('删除失败时保留列表中的行动', async () => {
  const { useTodoStore } = await server.ssrLoadModule(
    '/src/composables/useTodoStore.ts',
  )
  const store = useTodoStore()
  const requests: string[] = []

  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    requests.push(`${init?.method ?? 'GET'} ${url}`)
    if (init?.method === 'DELETE') {
      return jsonResponse(
        { success: false, error: { code: 'INTERNAL_ERROR', message: '服务端错误' } },
        500,
      )
    }
    return jsonResponse({ success: true, data: { items: [todoDto] } })
  }) as typeof fetch

  await store.loadTodos()
  assert.equal(store.todos.value.length, 1)

  await assert.rejects(() => store.deleteTodo('todo-a'))
  assert.equal(store.todos.value.length, 1)
  assert.equal(store.todos.value[0].id, 'todo-a')
  assert.equal(requests.at(-1), 'DELETE /api/v1/todos/todo-a')
})

test('删除成功后从列表移除该行动', async () => {
  const { useTodoStore } = await server.ssrLoadModule(
    '/src/composables/useTodoStore.ts',
  )
  const store = useTodoStore()

  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    if (init?.method === 'DELETE') {
      return jsonResponse({ success: true, data: { id: 'todo-a' } })
    }
    return jsonResponse({ success: true, data: { items: [todoDto] } })
  }) as typeof fetch

  await store.loadTodos()
  await store.deleteTodo('todo-a')
  assert.deepEqual(store.todos.value, [])
})

test('删除决定记录使用 DELETE /decisions/{id}', async () => {
  const { deleteDecision } = await server.ssrLoadModule('/src/api/decisions.ts')
  const requests: string[] = []

  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    requests.push(`${init?.method ?? 'GET'} ${String(input)}`)
    return jsonResponse({ success: true, data: { id: 'decision-a' } })
  }) as typeof fetch

  await deleteDecision('decision-a')
  assert.deepEqual(requests, ['DELETE /api/v1/decisions/decision-a'])
})
