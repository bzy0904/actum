import assert from 'node:assert/strict'
import { test } from 'node:test'
import { toQuickDecisionResult } from '../src/api/quickDecision.ts'

test('maps quick decision dto from snake_case to camelCase', () => {
  const result = toQuickDecisionResult({
    mode: 'quick',
    main_direction: '今晚可以先去跑 20 分钟',
    reason: '先动起来比反复纠结更有帮助。',
    next_step: '换上运动鞋，先出门走 5 分钟。',
    risk_notice: '',
    needs_clarification: false,
    clarifying_question: '',
    result_source: 'ai',
  })

  assert.equal(result.mode, 'quick')
  assert.equal(result.mainDirection, '今晚可以先去跑 20 分钟')
  assert.equal(result.reason, '先动起来比反复纠结更有帮助。')
  assert.equal(result.nextStep, '换上运动鞋，先出门走 5 分钟。')
  assert.equal(result.riskNotice, undefined)
  assert.equal(result.needsClarification, false)
  assert.equal(result.clarifyingQuestion, undefined)
  assert.equal(result.resultSource, 'ai')
})

test('keeps clarification question and non-empty risk notice', () => {
  const result = toQuickDecisionResult({
    mode: 'quick',
    main_direction: '',
    reason: '',
    next_step: '',
    risk_notice: '这不能替代专业医疗判断。',
    needs_clarification: true,
    clarifying_question: '你更在意今天的体力，还是这周的训练计划？',
    result_source: 'ai',
  })

  assert.equal(result.needsClarification, true)
  assert.equal(result.clarifyingQuestion, '你更在意今天的体力，还是这周的训练计划？')
  assert.equal(result.riskNotice, '这不能替代专业医疗判断。')
})
