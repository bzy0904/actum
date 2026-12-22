/**
 * Deep「把下一步加入我的行动」：总结 → 待办参数的纯函数测试。
 * 不渲染页面、不发请求、不依赖浏览器环境。
 */

import { test } from 'node:test'
import assert from 'node:assert/strict'

import { buildDeepTodoDraft } from '../src/data/deepTodoDraft.ts'

test('取选中的下一步作为标题与下一步，目标取原始问题', () => {
  const draft = buildDeepTodoDraft({
    question: '要不要换一份工作',
    nextStep: '先列出三条最在意的因素',
  })

  assert.deepEqual(draft, {
    title: '先列出三条最在意的因素',
    goal: '要不要换一份工作',
    nextAction: '先列出三条最在意的因素',
    dueDate: null,
    sourceType: 'deep',
  })
})

test('合并换行与连续空白，避免多行文本原样写进标题', () => {
  const draft = buildDeepTodoDraft({
    question: '  要不要\n换一份工作  ',
    nextStep: '先列出\n\n三条  最在意的因素',
  })

  assert.equal(draft.goal, '要不要 换一份工作')
  assert.equal(draft.title, '先列出 三条 最在意的因素')
  assert.equal(draft.nextAction, '先列出 三条 最在意的因素')
})

test('用户改写标题与下一步时以改写内容为准', () => {
  const draft = buildDeepTodoDraft({
    question: '要不要换一份工作',
    nextStep: '先列出三条最在意的因素',
    edits: { title: '梳理换工作的判断标准', nextAction: '今晚花 20 分钟写下来' },
  })

  assert.equal(draft.title, '梳理换工作的判断标准')
  assert.equal(draft.nextAction, '今晚花 20 分钟写下来')
  assert.equal(draft.goal, '要不要换一份工作')
})

test('改写留空时回退到选中的下一步', () => {
  const draft = buildDeepTodoDraft({
    question: '要不要换一份工作',
    nextStep: '先列出三条最在意的因素',
    edits: { title: '   ', nextAction: '' },
  })

  assert.equal(draft.title, '先列出三条最在意的因素')
  assert.equal(draft.nextAction, '先列出三条最在意的因素')
})

test('超长内容按后端字段限制截断', () => {
  const draft = buildDeepTodoDraft({
    question: '问'.repeat(600),
    nextStep: '步'.repeat(300),
    edits: { title: '标'.repeat(200), nextAction: '行'.repeat(300) },
  })

  assert.equal(draft.title.length, 80)
  assert.equal(draft.goal.length, 500)
  assert.equal(draft.nextAction.length, 200)
  assert.ok(draft.title.endsWith('…'))
  assert.ok(draft.goal.endsWith('…'))
  assert.ok(draft.nextAction.endsWith('…'))
})

test('缺少原始问题时抛出明确错误', () => {
  assert.throws(
    () => buildDeepTodoDraft({ question: '   ', nextStep: '先列出三条因素' }),
    /缺少原始问题/,
  )
})

test('没有选中下一步时抛出明确错误', () => {
  assert.throws(
    () => buildDeepTodoDraft({ question: '要不要换一份工作', nextStep: '' }),
    /请先选择一条下一步/,
  )
})

test('不修改入参', () => {
  const input = {
    question: '要不要换一份工作',
    nextStep: '先列出三条最在意的因素',
    edits: { title: '梳理判断标准', nextAction: '今晚写下来' },
  }
  const snapshot = JSON.parse(JSON.stringify(input))

  buildDeepTodoDraft(input)

  assert.deepEqual(input, snapshot)
})
