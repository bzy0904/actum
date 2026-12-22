/**
 * 深度思考草稿恢复/保存纯逻辑测试（零依赖，使用 Node 内置 node:test）。
 *
 * 运行方式（在 frontend 目录）：npm test
 *
 * 覆盖目标：
 * 1. 合法草稿可保存并恢复；
 * 2. 非法 JSON / 非法结构草稿不会破坏页面；
 * 3. clearDraft 能清空当前草稿；
 * 4. isDraftFor 按 trim 后的问题精确匹配，避免误恢复别的问题。
 */
import { test, beforeEach } from 'node:test'
import assert from 'node:assert/strict'
import {
  clearDraft,
  hasDraft,
  isDraftFor,
  loadDraft,
  saveDraft,
  type DeepDraft,
} from '../src/utils/deepDraft.ts'

class MemoryStorage {
  private store = new Map<string, string>()

  getItem(key: string): string | null {
    return this.store.has(key) ? (this.store.get(key) as string) : null
  }

  setItem(key: string, value: string): void {
    this.store.set(key, value)
  }

  removeItem(key: string): void {
    this.store.delete(key)
  }

  clear(): void {
    this.store.clear()
  }
}

declare global {
  // Node 测试环境没有浏览器 localStorage，这里注入最小实现。
  // eslint-disable-next-line no-var
  var localStorage: MemoryStorage
}

globalThis.localStorage = new MemoryStorage()

function validDraft(question = '要不要换工作'): DeepDraft {
  return {
    question,
    messages: [
      { id: 'u1', role: 'user', content: '我有点纠结', round: 1 },
      { id: 'a1', role: 'assistant', content: '你最在意什么？', round: 1 },
    ],
    canSummarize: false,
    summary: null,
    saved: false,
    draftInput: '我最在意收入和成长',
    updatedAt: 1234567890,
  }
}

beforeEach(() => {
  globalThis.localStorage.clear()
})

test('合法草稿可以保存并完整恢复', () => {
  const draft = validDraft()
  saveDraft(draft)

  assert.equal(hasDraft(), true)
  assert.deepEqual(loadDraft(), draft)
})

test('非法 JSON 草稿会被当作没有草稿处理', () => {
  globalThis.localStorage.setItem('shinian.deep.draft.v1:anonymous', '{not valid json')

  assert.equal(loadDraft(), null)
  assert.equal(hasDraft(), false)
})

test('结构不完整的草稿不会被恢复', () => {
  const broken = {
    question: '要不要换工作',
    messages: [{ id: 'u1', role: 'user' }],
    canSummarize: false,
    summary: null,
    saved: false,
    draftInput: '',
    updatedAt: 123,
  }
  globalThis.localStorage.setItem('shinian.deep.draft.v1:anonymous', JSON.stringify(broken))

  assert.equal(loadDraft(), null)
})

test('clearDraft 会清空当前草稿', () => {
  saveDraft(validDraft())
  assert.equal(hasDraft(), true)

  clearDraft()

  assert.equal(loadDraft(), null)
  assert.equal(hasDraft(), false)
})

test('isDraftFor 会 trim 后按问题精确匹配', () => {
  saveDraft(validDraft('  要不要换工作  '))

  assert.equal(isDraftFor('要不要换工作'), true)
  assert.equal(isDraftFor('要不要换工作 '), true)
  assert.equal(isDraftFor('要不要考研'), false)
})

test('A 用户保存草稿后，B 用户和匿名状态都不能读取或恢复', () => {
  const draft = validDraft('A 的职业选择')
  saveDraft(draft, 'user-a')

  assert.deepEqual(loadDraft('user-a'), draft)
  assert.equal(loadDraft('user-b'), null)
  assert.equal(loadDraft(null), null)
  assert.equal(hasDraft('user-b'), false)
  assert.equal(isDraftFor('A 的职业选择', 'user-b'), false)
})

test('B 用户保存或清理自己的草稿，不会影响 A 用户', () => {
  const draftA = validDraft('A 的草稿')
  const draftB = validDraft('B 的草稿')
  saveDraft(draftA, 'user-a')
  saveDraft(draftB, 'user-b')

  assert.deepEqual(loadDraft('user-a'), draftA)
  clearDraft('user-b')
  assert.equal(loadDraft('user-b'), null)
  assert.deepEqual(loadDraft('user-a'), draftA)
})

test('匿名草稿与登录用户草稿相互隔离', () => {
  const anonymousDraft = validDraft('匿名草稿')
  saveDraft(anonymousDraft)
  saveDraft(validDraft('登录后的草稿'), 'user-a')

  assert.deepEqual(loadDraft(), anonymousDraft)
  assert.equal(loadDraft('user-b'), null)
})

test('旧的无归属草稿不会恢复给任何登录用户', () => {
  globalThis.localStorage.setItem(
    'shinian.deep.draft.v1',
    JSON.stringify(validDraft('无法确认归属的旧草稿')),
  )

  assert.equal(loadDraft('user-a'), null)
  assert.equal(loadDraft('user-b'), null)
  assert.equal(loadDraft(), null)
})
