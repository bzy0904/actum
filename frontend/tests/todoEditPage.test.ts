import assert from 'node:assert/strict'
import { after, before, beforeEach, afterEach, test } from 'node:test'
import { createServer, type ViteDevServer } from 'vite'
import vue from '@vitejs/plugin-vue'
import { createRenderer, createSSRApp, nextTick, ssrContextKey } from 'vue'
import { renderToString } from '@vue/server-renderer'
import { routerKey } from 'vue-router'

let server: ViteDevServer
let component: any
let auth: any
let store: any
let page: any
let app: any
let requests: Array<{ method: string; body: any; version: string }> = []
let failCode = ''
let responseGate: Promise<void> | null = null
let dto: any
const originalFetch = globalThis.fetch
const renderer = createRenderer<any, any>({
  createElement: () => ({}), createText: () => ({}), createComment: () => ({}),
  insert: () => {}, remove: () => {}, setText: () => {}, setElementText: () => {},
  parentNode: () => null, nextSibling: () => null, patchProp: () => {},
})

before(async () => {
  server = await createServer({
    configFile: false, plugins: [vue()], root: process.cwd(), appType: 'custom',
    logLevel: 'silent', server: { middlewareMode: true, hmr: false },
  })
  component = (await server.ssrLoadModule('/src/views/ActionsView.vue')).default
  auth = (await server.ssrLoadModule('/src/composables/useAuth.ts')).useAuth()
  store = (await server.ssrLoadModule('/src/composables/useTodoStore.ts')).useTodoStore()
})

beforeEach(async () => {
  auth.user.value = null
  auth.user.value = { id: 'user-a' }
  failCode = ''
  responseGate = null
  requests = []
  dto = {
    id: 'todo-a', source_type: 'deep', title: 'Original title', goal: 'Original goal',
    next_action: 'Original step', due_date: '2027-01-02', status: 'todo', version: 2,
    stage_goal: null, status_note: null, created_at: '2026-12-20', updated_at: '2026-12-20',
    completed_at: null, expires_at: '2027-03-20',
  }
  globalThis.fetch = (async (input: any, init: any = {}) => {
    const method = init.method ?? 'GET'
    if (method === 'GET') return Response.json({ success: true, data: { items: [dto] } })
    requests.push({ method, body: init.body ? JSON.parse(init.body) : null, version: init.headers?.['If-Match'] })
    if (responseGate) await responseGate
    if (failCode) return Response.json({ success: false, error: { code: failCode, message: 'Save failed' } }, { status: failCode === 'VERSION_CONFLICT' ? 409 : 500 })
    if (method === 'POST' && String(input).endsWith('/progress')) return Response.json({ success: true, data: {
      id: 'progress-a', todo_id: dto.id, ...JSON.parse(init.body), occurred_at: '2026-12-20T10:00:00',
    } })
    if (method === 'POST' && String(input).endsWith('/growth-cards')) return Response.json({ success: true, data: {
      id: 'card-a', ...JSON.parse(init.body), completed_at: '2026-12-20T10:00:00',
    } })
    if (method === 'PATCH') dto = { ...dto, ...JSON.parse(init.body), version: dto.version + 1 }
    return Response.json({ success: true, data: dto })
  }) as typeof fetch
  app = renderer.createApp({ ...component, render: () => null })
  app.provide(routerKey, { push: () => {} })
  app.provide(ssrContextKey, { modules: new Set() })
  app.mount({})
  page = app._instance.setupState
  await store.loadTodos()
  await nextTick()
})

afterEach(() => app.unmount())
after(async () => { globalThis.fetch = originalFetch; await server.close() })

function edit() {
  if (page.editTargetId) page.closeEdit()
  page.openEdit(store.todos.value[0])
  page.editForm = { title: 'New title', goal: 'New goal', nextAction: 'New step', dueDate: '2028-02-03' }
}

async function html() {
  return renderToString(createSSRApp({ ...component, setup: () => page }))
}

test('save all four fields and render the updated card', async () => {
  edit()
  await page.submitEdit(store.todos.value[0])
  assert.deepEqual(requests[0], { method: 'PATCH', version: '"2"', body: {
    title: 'New title', goal: 'New goal', next_action: 'New step', due_date: '2028-02-03',
  } })
  const output = await html()
  for (const value of ['New title', 'New goal', 'New step', '2 月 3 日']) assert.ok(output.includes(value))
  assert.equal(page.editTargetId, null)
  assert.equal(store.todos.value[0].version, 3)
})

test('cancel leaves the original record unchanged and sends no request', async () => {
  edit()
  page.closeEdit()
  assert.equal(requests.length, 0)
  assert.equal(store.todos.value[0].title, 'Original title')
  assert.equal(page.editTargetId, null)
  assert.ok((await html()).includes('Original title'))
})

test('server failure retains the input, original card and visible error', async () => {
  edit()
  failCode = 'INTERNAL_ERROR'
  await page.submitEdit(store.todos.value[0])
  assert.equal(page.editForm.title, 'New title')
  assert.equal(store.todos.value[0].title, 'Original title')
  assert.equal(page.editTargetId, 'todo-a')
  assert.ok(page.editError)
  assert.ok((await html()).includes('role="alert"'))
})

test('conflict retains input and the version captured when editing began', async () => {
  edit()
  store.todos.value[0].version = 9
  failCode = 'VERSION_CONFLICT'
  await page.submitEdit(store.todos.value[0])
  assert.equal(requests[0].version, '"2"')
  assert.equal(page.editForm.title, 'New title')
  assert.equal(page.editTargetId, 'todo-a')
  assert.match(page.editError, /已保留/)
})

test('blank and overlong fields are rejected before sending', async () => {
  edit()
  for (const [field, value] of [['title', '  '], ['goal', 'x'.repeat(501)], ['nextAction', 'x'.repeat(201)]]) {
    edit()
    page.editForm[field] = value
    await page.submitEdit(store.todos.value[0])
    assert.ok(page.editError)
  }
  assert.equal(requests.length, 0)
})

test('clear date sends null and renders no deadline', async () => {
  edit()
  page.editForm.dueDate = ''
  await page.submitEdit(store.todos.value[0])
  assert.equal(requests[0].body.due_date, null)
  assert.equal(store.todos.value[0].dueDateRaw, null)
  assert.ok((await html()).includes('暂无截止日期'))
})

test('account switch clears editor and ignores a late save', async () => {
  edit()
  let release!: () => void
  responseGate = new Promise<void>(resolve => { release = resolve })
  const saving = page.submitEdit(store.todos.value[0])
  auth.user.value = { id: 'user-b' }
  release()
  await saving
  assert.equal(page.editTargetId, null)
  assert.equal(page.editForm.title, '')
  assert.equal(page.feedback, null)
  assert.deepEqual(store.todos.value, [])
})

test('status transition and delete still work after editing', async () => {
  edit()
  await page.submitEdit(store.todos.value[0])
  await page.applyNextAction(store.todos.value[0])
  assert.equal(requests[1].version, '"3"')
  assert.equal(store.todos.value[0].status, 'doing')
  page.openDelete(store.todos.value[0])
  await page.confirmDelete()
  assert.equal(requests[2].method, 'DELETE')
  assert.deepEqual(store.todos.value, [])
})

test('editing preserves progress and completion with a growth card', async () => {
  edit()
  await page.submitEdit(store.todos.value[0])
  page.progressForm = { summary: 'Read a chapter', obstacle: '', nextStep: 'Take notes' }
  await page.submitProgress(store.todos.value[0])
  assert.equal(store.progressByTodo.value['todo-a'][0].summary, 'Read a chapter')
  page.openGrowthDialog(store.todos.value[0])
  await page.saveGrowthCard({ name: 'Reading', achievement: 'Finished', reflection: 'Useful' })
  assert.equal(store.todos.value[0].status, 'done')
  assert.equal(page.growthDialogOpen, false)
  assert.equal(page.feedback.tone, 'success')
  assert.equal(requests[3].body.source_todo_id, 'todo-a')
  assert.equal(store.progressByTodo.value['todo-a'].length, 1)
})

test('saving prevents duplicate submissions and competing destructive actions', async () => {
  edit()
  let release!: () => void
  responseGate = new Promise<void>(resolve => { release = resolve })
  const todo = store.todos.value[0]
  const saving = page.submitEdit(todo)
  await page.submitEdit(todo)
  await page.applyNextAction(todo)
  page.openDelete(todo)
  page.openGrowthDialog(todo)
  page.openNote(todo.id, 'pause')
  assert.equal(requests.length, 1)
  assert.equal(page.deleteDialogOpen, false)
  assert.equal(page.growthDialogOpen, false)
  assert.equal(page.noteDraft, null)
  release()
  await saving
})
