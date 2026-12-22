/**
 * 快速决定「朋友式理由」生成测试（零依赖，使用 Node 内置 node:test）。
 *
 * 运行方式（在 frontend 目录）：npm test
 * 该目录不在 tsconfig.app.json 的 include 范围内，不参与 vue-tsc 构建。
 *
 * 覆盖目标：
 * 1. 实际分类与其正反模板存在性；
 * 2. {action} 占位符替换与 20–50 个汉字的长度；
 * 3. yes 池无反向指令表达（定向检测，避免误报「别犹豫」这类正向劝说）；
 * 4. 真实抽取函数 mockQuickReason 在任意随机点都保持方向一致。
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import {
  QUICK_REASON_BANK,
  QUICK_REASON_MAX_LENGTH,
  QUICK_REASON_MIN_LENGTH,
  mockQuickReason,
} from '../src/data/mock/quickDecisionReason.ts'
import type {
  QuickOutcome,
  QuickOutcomeCategory,
  QuickOutcomeKind,
} from '../src/types/quickDecision.ts'

/** 实际存在的分类（6 个基础分类 + 后续新增的二选一 choice） */
const EXPECTED_CATEGORIES: QuickOutcomeCategory[] = [
  'go',
  'buy',
  'eat',
  'signup',
  'do',
  'choice',
  'yesno',
]

/** 每类用于替换 {action} 的真实动作短语 */
const ACTION_BY_CATEGORY: Record<QuickOutcomeCategory, string> = {
  go: '去健身房',
  buy: '买这个包',
  eat: '吃火锅',
  signup: '报名课程',
  do: '开始写稿',
  choice: '去健身',
  yesno: '',
}

/** 只统计汉字（CJK 统一表意文字），标点、数字、括号不计入 */
function hanCount(text: string): number {
  return (text.match(/[\u4e00-\u9fff]/g) ?? []).length
}

/**
 * yes 池的反向指令检测。
 * 只匹配「否定词 + 具体动作」或明确的「算了」，不裸匹配「别 / 不」，
 * 以免把「别犹豫了」「别想太多」「别给自己留遗憾」等正向劝说误判为反向。
 */
const REVERSE_DIRECTIVE =
  /先?别(去|买|吃|报|做|选|尝试|开始)|不要(去|买|吃|报|做|选)|不用(去|买|吃|做)|不必(去|买|做)|还是(算了|别)|算了/

/** 按分类与方向构造真实结果对象，action 取该类别的动作短语 */
function buildOutcome(category: QuickOutcomeCategory, kind: QuickOutcomeKind): QuickOutcome {
  const action = ACTION_BY_CATEGORY[category]
  return {
    kind,
    text: kind === 'yes' ? action || '是' : action ? `先不${action}` : '否',
    category,
    action: category === 'yesno' ? null : action,
  }
}

/** 某个分类 + 方向上所有模板替换 {action} 后的文案集合 */
function filledTemplates(category: QuickOutcomeCategory, kind: QuickOutcomeKind): Set<string> {
  const action = category === 'yesno' ? '' : ACTION_BY_CATEGORY[category]
  return new Set(
    QUICK_REASON_BANK[category][kind].map((template) => template.replace('{action}', action)),
  )
}

// ---- 1. 分类与模板存在性 ----

test('模板存在性：实际 7 个分类均有正反方向，且每类每个方向至少 1 条', () => {
  assert.deepEqual(
    Object.keys(QUICK_REASON_BANK).sort(),
    [...EXPECTED_CATEGORIES].sort(),
    '模板库分类应与实际业务分类一致（6 个基础分类 + choice）',
  )
  for (const category of EXPECTED_CATEGORIES) {
    for (const kind of ['yes', 'no'] as const) {
      const pool = QUICK_REASON_BANK[category][kind]
      assert.ok(Array.isArray(pool), `${category}.${kind} 应为数组`)
      assert.ok(pool.length >= 1, `${category}.${kind} 至少应有 1 条模板`)
      for (const template of pool) {
        assert.equal(typeof template, 'string', `${category}.${kind} 模板应为字符串`)
        assert.ok(template.trim().length > 0, `${category}.${kind} 不应存在空模板`)
      }
    }
  }
})

// ---- 2. 占位符替换与长度 ----

test('占位符替换：含 {action} 的模板替换后不残留占位符，且插入真实动作', () => {
  let replacedCount = 0
  for (const category of EXPECTED_CATEGORIES) {
    const action = ACTION_BY_CATEGORY[category]
    for (const kind of ['yes', 'no'] as const) {
      for (const template of QUICK_REASON_BANK[category][kind]) {
        if (!template.includes('{action}')) continue
        replacedCount += 1
        const filled = template.replace('{action}', action)
        assert.ok(!filled.includes('{'), `${category}.${kind} 替换后不应残留占位符：${filled}`)
        assert.ok(filled.includes(action), `${category}.${kind} 替换后应包含动作「${action}」`)
      }
    }
  }
  assert.ok(replacedCount > 0, '应至少存在一条含 {action} 的模板，测试才有意义')
})

test('长度：所有模板替换后为 20–50 个汉字（仅统计汉字）', () => {
  for (const category of EXPECTED_CATEGORIES) {
    const action = ACTION_BY_CATEGORY[category]
    for (const kind of ['yes', 'no'] as const) {
      for (const template of QUICK_REASON_BANK[category][kind]) {
        const filled = template.replace('{action}', action)
        const count = hanCount(filled)
        assert.ok(
          count >= QUICK_REASON_MIN_LENGTH && count <= QUICK_REASON_MAX_LENGTH,
          `${category}.${kind} 汉字数 ${count} 超出 ${QUICK_REASON_MIN_LENGTH}–${QUICK_REASON_MAX_LENGTH}：${filled}`,
        )
      }
    }
  }
})

// ---- 3. yes 池方向 ----

test('yes 池：不含反向指令表达，且检测规则本身能识别真实反向句', () => {
  // 正向样本：确认规则不会误报常见的正向劝说
  for (const benign of ['别犹豫了，先去做吧', '别想太多，先动起来', '别给自己留遗憾']) {
    assert.equal(REVERSE_DIRECTIVE.test(benign), false, `不应误报正向劝说：${benign}`)
  }
  // 负向样本：确认规则确实能抓到反向指令，避免测试形同虚设
  for (const reversed of ['别去了', '先别买了', '不要报名', '还是算了', '算了']) {
    assert.equal(REVERSE_DIRECTIVE.test(reversed), true, `应识别为反向表达：${reversed}`)
  }
  // 实际 yes 池
  for (const category of EXPECTED_CATEGORIES) {
    const action = ACTION_BY_CATEGORY[category]
    for (const template of QUICK_REASON_BANK[category].yes) {
      const filled = template.replace('{action}', action)
      assert.equal(
        REVERSE_DIRECTIVE.test(filled),
        false,
        `yes 池不应出现反向表达：${category} / ${filled}`,
      )
    }
  }
})

// ---- 4. 真实抽取函数的方向一致性 ----

test('mockQuickReason：任意随机点都只从结果对应方向的池中取理由', () => {
  const randomPoints = [0, 0.25, 0.5, 0.75, 0.999, 1]
  for (const category of EXPECTED_CATEGORIES) {
    for (const kind of ['yes', 'no'] as const) {
      const outcome = buildOutcome(category, kind)
      const allowed = filledTemplates(category, kind)
      for (const point of randomPoints) {
        const reason = mockQuickReason(outcome, { random: () => point })
        assert.ok(
          allowed.has(reason),
          `${category}.${kind} 在随机点 ${point} 抽到了其他方向的理由：${reason}`,
        )
      }
    }
  }
})

test('mockQuickReason：随机边界命中首条与末条，且不修改结果对象', () => {
  const outcome = buildOutcome('go', 'yes')
  const snapshot = structuredClone(outcome)
  const pool = QUICK_REASON_BANK.go.yes

  assert.equal(mockQuickReason(outcome, { random: () => 0 }), pool[0].replace('{action}', outcome.action ?? ''))
  assert.equal(
    mockQuickReason(outcome, { random: () => 1 }),
    pool[pool.length - 1].replace('{action}', outcome.action ?? ''),
  )
  assert.deepEqual(outcome, snapshot, '抽取理由不应修改传入的结果对象')
})

test('mockQuickReason：choice 用当前选中选项填充动作，正反方向各取本方向模板', () => {
  const yesOutcome: QuickOutcome = { kind: 'yes', text: '去健身', category: 'choice', action: '去健身' }
  const noOutcome: QuickOutcome = { kind: 'no', text: '先不休息', category: 'choice', action: '休息' }

  const yesReason = mockQuickReason(yesOutcome, { random: () => 0 })
  const noReason = mockQuickReason(noOutcome, { random: () => 0 })

  assert.ok(yesReason.includes('去健身'), `choice 正向理由应使用选中选项：${yesReason}`)
  assert.equal(yesReason, QUICK_REASON_BANK.choice.yes[0].replace('{action}', '去健身'))
  assert.ok(noReason.includes('休息'), `choice 反向理由应使用当前选项：${noReason}`)
  assert.equal(noReason, QUICK_REASON_BANK.choice.no[0].replace('{action}', '休息'))
})
