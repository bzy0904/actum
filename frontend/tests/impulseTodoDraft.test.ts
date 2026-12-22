/**
 * D2：四种 Impulse 确认动作到待办参数的转换测试。
 * 纯函数测试，不渲染页面、不发请求、不依赖浏览器环境。
 */

import { test } from 'node:test'
import assert from 'node:assert/strict'

import {
  buildImpulseTodoDraft,
  toCreateTodoBody,
} from '../src/data/impulseTodoDraft.ts'
import type { ImpulseInterceptionResult } from '../src/types/impulseInterception.ts'

function makeResult(
  overrides: Partial<ImpulseInterceptionResult> = {},
): ImpulseInterceptionResult {
  return {
    mode: 'impulse',
    acknowledgement: '你想在今晚下单这台相机。',
    motiveSummary: '可能是想尽快结束反复比较带来的消耗。',
    motives: [
      { id: 'm1', statement: '也许想快点结束比较', basis: '你提到已经看了很久' },
    ],
    motivesNote: '以上只是根据你的描述做出的可能推测。',
    costs: [
      {
        key: 'economic',
        label: '经济成本',
        status: 'known',
        detail: '约 8000 元',
        toVerify: null,
      },
    ],
    unknowns: [],
    alternatives: [
      {
        id: 'a1',
        title: '先租一台用一周',
        description: '周末租一台，记录真实使用频率',
        validationSignal: '一周内使用超过三次',
      },
      {
        id: 'a2',
        title: '先把旧相机修好',
        description: '先问维修报价，再决定是否换新',
        validationSignal: '维修费低于五百',
      },
    ],
    coolingPeriod: {
      suggestedDays: 3,
      rationale: '金额较大，且不是急用',
      duringPeriod: ['记录想买的次数', '列出替代方案'],
      revisitConditions: ['三天后仍然想买'],
    },
    needsClarification: false,
    clarifyingQuestion: null,
    resultSource: 'ai',
    ...overrides,
  }
}

test('采纳替代方案：使用第一个替代方案的标题与说明', () => {
  const draft = buildImpulseTodoDraft({
    action: 'adopt',
    result: makeResult(),
    question: '想买一台八千元的相机',
  })

  assert.equal(draft.title, '先租一台用一周')
  assert.equal(draft.nextAction, '周末租一台，记录真实使用频率')
  assert.equal(draft.goal, '想买一台八千元的相机')
  assert.equal(draft.dueDate, null)
  assert.equal(draft.sourceType, 'impulse')
})

test('采纳替代方案：可以指定第二个替代方案', () => {
  const draft = buildImpulseTodoDraft({
    action: 'adopt',
    result: makeResult(),
    question: '想换相机',
    alternativeIndex: 1,
  })

  assert.equal(draft.title, '先把旧相机修好')
  assert.equal(draft.nextAction, '先问维修报价，再决定是否换新')
})

test('采纳替代方案：没有替代方案时明确报错', () => {
  assert.throws(
    () =>
      buildImpulseTodoDraft({
        action: 'adopt',
        result: makeResult({ alternatives: [] }),
        question: '想买一台相机',
      }),
    /没有可采纳的替代方案/,
  )
})

test('修改方案：使用用户编辑后的标题与下一步', () => {
  const draft = buildImpulseTodoDraft({
    action: 'modify',
    result: makeResult(),
    question: '想买一台相机',
    edits: { title: '先借用朋友的相机', nextAction: '这个周末约朋友外拍' },
  })

  assert.equal(draft.title, '先借用朋友的相机')
  assert.equal(draft.nextAction, '这个周末约朋友外拍')
  assert.equal(draft.dueDate, null)
})

test('修改方案：下一步留空时回退到替代方案的说明', () => {
  const draft = buildImpulseTodoDraft({
    action: 'modify',
    result: makeResult(),
    question: '想买一台相机',
    edits: { title: '先借用朋友的相机', nextAction: '   ' },
  })

  assert.equal(draft.nextAction, '周末租一台，记录真实使用频率')
})

test('修改方案：标题为空时报错，不生成空标题待办', () => {
  assert.throws(
    () =>
      buildImpulseTodoDraft({
        action: 'modify',
        result: makeResult(),
        question: '想买一台相机',
        edits: { title: '   ' },
      }),
    /请先填写修改后的方案标题/,
  )
})

test('设置冷静期：按建议天数生成到期日', () => {
  const draft = buildImpulseTodoDraft({
    action: 'cooling',
    result: makeResult(),
    question: '想买一台八千元的相机',
    today: new Date(2026, 11, 14),
  })

  assert.equal(draft.title, '冷静期：想买一台八千元的相机')
  assert.equal(draft.dueDate, '2026-12-17')
  assert.equal(draft.nextAction, '记录想买的次数')
  assert.equal(draft.goal, '想买一台八千元的相机')
})

test('设置冷静期：跨月时日期计算正确，天数至少为 1', () => {
  const draft = buildImpulseTodoDraft({
    action: 'cooling',
    result: makeResult({
      coolingPeriod: {
        suggestedDays: 0,
        rationale: '金额较小',
        duringPeriod: [],
        revisitConditions: [],
      },
    }),
    question: '想买一个包',
    today: new Date(2026, 11, 31),
  })

  assert.equal(draft.dueDate, '2027-01-01')
  assert.equal(draft.nextAction, '冷静期内先不执行这件事，到期后重新评估')
})

test('仍决定执行：用原始问题作为标题，不附加劝阻文案', () => {
  const draft = buildImpulseTodoDraft({
    action: 'proceed',
    result: makeResult(),
    question: '想买一台八千元的相机',
  })

  assert.equal(draft.title, '想买一台八千元的相机')
  assert.equal(draft.goal, '想买一台八千元的相机')
  assert.equal(draft.nextAction, '按原计划执行，并记录实际结果')
  assert.equal(draft.dueDate, null)
})

test('标题、目标、下一步超过后端限制时按上限截断', () => {
  const longQuestion = '想'.repeat(600)
  const draft = buildImpulseTodoDraft({
    action: 'proceed',
    result: makeResult(),
    question: longQuestion,
  })

  assert.equal(draft.title.length, 80)
  assert.ok(draft.title.endsWith('…'))
  assert.equal(draft.goal.length, 500)
  assert.ok(draft.goal.endsWith('…'))
  assert.ok(draft.nextAction.length <= 200)
})

test('多行描述与连续空格会被合并为单行', () => {
  const draft = buildImpulseTodoDraft({
    action: 'adopt',
    result: makeResult({
      alternatives: [
        {
          id: 'a1',
          title: '  先  租一台\n用一周  ',
          description: '周末租一台，\n记录真实使用频率',
          validationSignal: '一周内使用超过三次',
        },
      ],
    }),
    question: '想 买\n一台相机',
  })

  assert.equal(draft.title, '先 租一台 用一周')
  assert.equal(draft.nextAction, '周末租一台， 记录真实使用频率')
  assert.equal(draft.goal, '想 买 一台相机')
})

test('转换请求体时使用后端 snake_case 字段', () => {
  const draft = buildImpulseTodoDraft({
    action: 'cooling',
    result: makeResult(),
    question: '想买一台相机',
    today: new Date(2026, 11, 14),
  })

  assert.deepEqual(toCreateTodoBody(draft), {
    title: '冷静期：想买一台相机',
    goal: '想买一台相机',
    next_action: '记录想买的次数',
    due_date: '2026-12-17',
    source_type: 'impulse',
  })
})

test('转换过程不修改传入的 AI 结果', () => {
  const result = makeResult()
  const snapshot = JSON.stringify(result)

  buildImpulseTodoDraft({ action: 'adopt', result, question: '想买一台相机' })
  buildImpulseTodoDraft({ action: 'cooling', result, question: '想买一台相机' })

  assert.equal(JSON.stringify(result), snapshot)
})
