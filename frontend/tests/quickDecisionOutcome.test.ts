/**
 * 快速决定的矛盾意愿识别测试（零依赖，使用 Node 内置 node:test）。
 *
 * 运行方式（在 frontend 目录）：npm test
 * 该目录不在 tsconfig.app.json 的 include 范围内，不参与 vue-tsc 构建。
 */
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { buildOutcomePhrases } from '../src/data/quickDecisionOutcome.ts'

/** 断言回退为「是 / 否」 */
function expectFallback(question: string) {
  const phrases = buildOutcomePhrases(question)
  assert.equal(phrases.category, 'yesno', `「${question}」应回退为是/否`)
  assert.equal(phrases.positive, '是', `「${question}」的正向兜底文案`)
  assert.equal(phrases.negative, '否', `「${question}」的负向兜底文案`)
}

/** 断言识别为二选一 */
function expectChoice(question: string, left: string, right: string) {
  const phrases = buildOutcomePhrases(question)
  assert.equal(phrases.category, 'choice', `「${question}」应识别为二选一`)
  assert.equal(phrases.positive, left, `「${question}」的第一个选项`)
  assert.equal(phrases.negative, right, `「${question}」的第二个选项`)
}

// ---- 正向回归 ----

test('正向：今天的两个意愿共享时间前缀', () => {
  expectChoice('今天想健身，但又想休息', '今天健身', '今天休息')
})

test('正向：反序动作顺序仍能识别', () => {
  expectChoice('想休息，但又想健身', '休息', '健身')
})

test('正向：打算 + 不过又', () => {
  expectChoice('我打算健身，不过又想休息', '健身', '休息')
})

test('正向：裸「又」连接两个意愿', () => {
  expectChoice('想健身又想休息', '健身', '休息')
})

test('正向：时间词后的「又」被跳过，后续「又」仍作连接词', () => {
  expectChoice('今天又想健身又想休息', '今天健身', '今天休息')
})

test('正向：句首「又」保持原行为', () => {
  expectChoice('又想健身又想休息', '健身', '休息')
})

test('正向：并存语义（学英语 / 学日语）保持现有 choice 口径', () => {
  expectChoice('想学英语又想学日语', '学英语', '学日语')
})

// ---- 失败兜底：命中矛盾入口但拆不出干净两侧 ----

test('兜底：裸「又」后接原因，不拼进动作', () => {
  expectFallback('想健身又有点累')
})

test('兜底：裸「又」后接评价，不拼进动作', () => {
  expectFallback('想买房又好贵')
})

test('兜底：强转折后接原因', () => {
  expectFallback('想健身，但是又有点累')
})

test('兜底：单字「但」+ 无时间，不拼进动作', () => {
  expectFallback('想健身，但问题是没时间')
})

test('兜底：宾语里出现第二个时间词与动作词', () => {
  expectFallback('今天想健身明天休息')
})

test('兜底：两个不同时间的计划', () => {
  expectFallback('今天想健身，明天想休息')
})

test('兜底：两侧时间不一致', () => {
  expectFallback('今天想健身但又明天想休息')
})

// ---- 反向识别防护 ----

test('防护：右侧是评价，不推断否定选项', () => {
  expectFallback('想买这个，但是又觉得有点贵')
})

test('防护：右侧是否定动作，不推断「待在家」', () => {
  expectFallback('想出去玩，可是又不想出门')
})

test('防护：倒序否定本轮仍回退', () => {
  expectFallback('不想出门，但是又想出去玩')
})

test('防护：裸「又」后接否定状态', () => {
  expectFallback('今天想跑步，又有点不想动')
})

test('防护：右侧是否定原因', () => {
  expectFallback('想健身，但是又不想花钱')
})

test('防护：右侧带并列副词「还」，不当作第二个选项', () => {
  expectFallback('想健身，但是还想休息')
})

test('防护：疑问前缀 + 转折，不拆成两个选项', () => {
  expectFallback('要不要去健身但又想休息')
})

test('防护：两侧完全相同', () => {
  expectFallback('想健身又想健身')
})

test('防护：三个及以上意愿', () => {
  expectFallback('想健身但是想休息又想睡觉')
})

// ---- 误识别防护 ----

test('误识别：不但…而且…是递进不是矛盾', () => {
  expectFallback('不但想健身，而且还想跑步')
})

test('误识别：非但…而且…是递进不是矛盾', () => {
  expectFallback('非但想买而且还想吃')
})

test('误识别：不仅…而且…是递进不是矛盾', () => {
  expectFallback('不仅想健身而且想跑步')
})

test('误识别：单个意愿里的「又」不拆成两个选项', () => {
  const phrases = buildOutcomePhrases('今天又想去健身了')
  assert.equal(phrases.category, 'go')
  assert.equal(phrases.positive, '今天去健身了')
  assert.equal(phrases.negative, '今天先不去健身了')
})

// ---- 单意愿守卫：确认新增宾语守卫不误伤正常输入 ----

test('守卫：正常的单个动作不受影响', () => {
  const phrases = buildOutcomePhrases('今天去健身')
  assert.equal(phrases.category, 'go')
  assert.equal(phrases.positive, '今天去健身')
  assert.equal(phrases.negative, '今天先不去健身')
})

test('守卫：带数量宾语的单个动作不受影响', () => {
  const phrases = buildOutcomePhrases('想买一杯奶茶')
  assert.equal(phrases.category, 'buy')
  assert.equal(phrases.positive, '买一杯奶茶')
  assert.equal(phrases.negative, '先不买一杯奶茶')
})

test('守卫：时间前缀 + 单个动作不受影响', () => {
  const phrases = buildOutcomePhrases('明天去跑步')
  assert.equal(phrases.category, 'go')
  assert.equal(phrases.positive, '明天去跑步')
  assert.equal(phrases.negative, '明天先不去跑步')
})

test('守卫：宾语里的时间词不是第二个分句时不误伤', () => {
  const phrases = buildOutcomePhrases('去明天的聚会')
  assert.equal(phrases.category, 'go')
  assert.equal(phrases.positive, '去明天的聚会')
  assert.equal(phrases.negative, '先不去明天的聚会')
})

// ---- 残留转折词（但 / 却）：仅在宾语守卫中判断，不在原句任意位置匹配 ----

test('兜底：宾语残留「但」的第二分句', () => {
  expectFallback('想健身但问题是很忙')
})

test('兜底：宾语残留「却」的评价', () => {
  expectFallback('想买这个却很贵')
})

test('守卫：正常单意愿不受「但 / 却」守卫影响', () => {
  const phrases = buildOutcomePhrases('今天去健身')
  assert.equal(phrases.category, 'go')
  assert.equal(phrases.positive, '今天去健身')
  assert.equal(phrases.negative, '今天先不去健身')
})
