import assert from 'node:assert/strict'
import { test } from 'node:test'
import { toImpulseInterceptionResult } from '../src/api/impulseReview.ts'

test('maps impulse review dto from snake_case to camelCase', () => {
  const result = toImpulseInterceptionResult({
    mode: 'impulse',
    acknowledgement: '先停一下，看看这件事的代价。',
    motive_summary: '推动你的可能既有真实需求，也有当下的情绪。',
    motives: [{ id: 'm-1', statement: '你可能想尽快结束纠结。', basis: '你提到想马上决定。' }],
    motives_note: '以上只是根据你的描述做出的可能推测，不是心理测评结论。如果你不认同，可以直接跳过。',
    costs: [
      {
        key: 'economic',
        label: '经济成本',
        status: 'known',
        detail: '你提到了具体金额。',
        to_verify: null,
      },
      {
        key: 'time',
        label: '时间成本',
        status: 'unknown',
        detail: null,
        to_verify: '需要投入多少时间。',
      },
    ],
    unknowns: ['这笔钱占可支配资金的比例'],
    alternatives: [
      {
        id: 'a-1',
        title: '先放进清单观察几天',
        description: '暂时不付款。',
        validation_signal: '几天后仍能说出具体使用场景。',
      },
    ],
    cooling_period: {
      suggested_days: 3,
      rationale: '金额不高，三天足够。',
      during_period: ['记录想起它的次数。'],
      revisit_conditions: ['三天后仍想买。'],
    },
    needs_clarification: false,
    clarifying_question: null,
    risk_notice: null,
    result_source: 'ai',
  })

  assert.equal(result.mode, 'impulse')
  assert.equal(result.motiveSummary, '推动你的可能既有真实需求，也有当下的情绪。')
  assert.equal(result.motives[0].id, 'm-1')
  assert.equal(result.costs[0].status, 'known')
  assert.equal(result.costs[0].detail, '你提到了具体金额。')
  assert.equal(result.costs[1].toVerify, '需要投入多少时间。')
  assert.equal(result.alternatives[0].validationSignal, '几天后仍能说出具体使用场景。')
  assert.equal(result.coolingPeriod.suggestedDays, 3)
  assert.equal(result.coolingPeriod.duringPeriod[0], '记录想起它的次数。')
  assert.equal(result.riskNotice, undefined)
  assert.equal(result.needsClarification, false)
  assert.equal(result.clarifyingQuestion, null)
  assert.equal(result.resultSource, 'ai')
  assert.equal(result.isMock, undefined)
})

test('maps clarification dto with empty analysis and risk notice', () => {
  const result = toImpulseInterceptionResult({
    mode: 'impulse',
    acknowledgement: '',
    motive_summary: '',
    motives: [],
    motives_note: '以上只是根据你的描述做出的可能推测，不是心理测评结论。如果你不认同，可以直接跳过。',
    costs: [],
    unknowns: [],
    alternatives: [],
    cooling_period: {
      suggested_days: 0,
      rationale: '',
      during_period: [],
      revisit_conditions: [],
    },
    needs_clarification: true,
    clarifying_question: '你具体想做什么？',
    risk_notice: '这件事涉及医疗判断，建议咨询专业人士。',
    result_source: 'ai',
  })

  assert.equal(result.needsClarification, true)
  assert.equal(result.clarifyingQuestion, '你具体想做什么？')
  assert.equal(result.riskNotice, '这件事涉及医疗判断，建议咨询专业人士。')
  assert.deepEqual(result.motives, [])
  assert.equal(result.coolingPeriod.suggestedDays, 0)
})
