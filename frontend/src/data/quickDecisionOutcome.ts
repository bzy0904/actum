/**
 * 快速决定的随机结果生成（纯函数，不依赖 Vue、网络和 AI）。
 *
 * 设计原则：
 * 1. 随机只决定「做 / 不做」的方向，文案由问题本身决定，保证结果与问题对应；
 * 2. 先识别动作类别，再拆出「动词 + 宾语」，避免简单关键词替换造成的生硬表达；
 * 3. 无法可靠识别时回退到「是 / 否」，不强行拼接。
 *
 * 该文件可在后续阶段被页面、Mock 理由生成和测试直接复用。
 */
import type {
  QuickOutcome,
  QuickOutcomeCategory,
  QuickOutcomeKind,
} from '../types/quickDecision'

export interface QuickOutcomeOptions {
  /** 随机源，返回 [0, 1)；注入后便于测试边界与分布 */
  random?: () => number
}

export interface QuickOutcomePhrases {
  /** 识别出的动作类别 */
  category: QuickOutcomeCategory
  /** 正向表达，如「今天去健身房」 */
  positive: string
  /** 负向表达，如「今天先不去健身房」 */
  negative: string
  /** 正向动作短语，兜底为 null */
  action: string | null
  /** 负向动作短语：仅二选一时需要（negative 本身就是选项，而不是「先不 + action」） */
  negativeAction?: string | null
}

/** 可识别的时间前缀：放在结果里更贴合提问语境 */
// 「大后天」必须排在「后天」之前：extractAnyTimePrefix 用 includes 匹配，
// 「大后天」包含「后天」，若先匹配到「后天」会把「大后天」误判成「后天」。
const TIME_PREFIXES = ['今天', '今晚', '大后天', '后天', '前天', '明天', '明早', '这周', '本周', '周末', '现在', '下午', '晚上', '中午', '早上']

/** 客套 / 主语前缀，先剥掉再识别动作 */
const POLITE_PREFIX =
  /^(?:我想问一下|我想问问|想问你|请问|想问下|我想|我在考虑|我在纠结|你觉得|你说|大家说|我)/

/** 疑问前缀，剥掉后再识别动作 */
const QUESTION_PREFIX =
  /^(?:要不要|该不该|应不应该|是否应该|是否|需不需要|值不值得|能不能|可不可以|会不会)/

/** 「A 还是/或者 不 A」形式，先归一为单个动词 */
const AB_OR_NOT_A = /(报名|参加|去|买|吃|喝|学|看|写|做|练)(?:还是|或者)不\1/

/** 「A 不 A」形式，先归一为单个动词 */
const AB_NOT_A = /(报名|参加|去|买|吃|喝|学|看|写|做|练|跑)不\1/

/**
 * 双字动作的「X 不 XY」「XY 不 XY」变体，归一为结果里要用的动作词。
 * 只覆盖词表内的双字动作，避免把「吃不吃火锅」误当作「吃 不 吃火」。
 */
const COMPOUND_AB_NOT_A: ReadonlyArray<{ a: string; ab: string; action: string }> = [
  { a: '健', ab: '健身', action: '健身' },
  { a: '跑', ab: '跑步', action: '跑' },
  { a: '学', ab: '学习', action: '学习' },
  { a: '报', ab: '报名', action: '报名' },
]

/**
 * 动作类别规则，按顺序匹配。
 * 顺序有讲究：报名优先于「去」（报名参加），买 / 吃优先于「去」（去买菜、去吃火锅）。
 */
const CATEGORY_RULES: ReadonlyArray<{
  category: Exclude<QuickOutcomeCategory, 'yesno'>
  verbs: readonly string[]
}> = [
  { category: 'signup', verbs: ['报名', '报班', '报课', '报考'] },
  { category: 'buy', verbs: ['购买', '下单', '入手', '买'] },
  { category: 'eat', verbs: ['点外卖', '吃', '喝'] },
  { category: 'go', verbs: ['前往', '参加', '见面', '旅行', '旅游', '出发', '去'] },
  {
    category: 'do',
    verbs: [
      '打电话',
      '发消息',
      '换工作',
      '辞职',
      '修理',
      '整理',
      '联系',
      '开始',
      '表白',
      '道歉',
      '接受',
      '拒绝',
      '休息',
      '健身',
      '练',
      '写',
      '看',
      '读',
      '学',
      '做',
      '跑',
    ],
  },
]

/** 宾语最长期望长度，过长的宾语会让结果句子变得生硬 */
const MAX_OBJECT_LENGTH = 12

/**
 * 单字动词被这些复合词占用时不应单独识别。
 * 只跳过被占用的位置，句子中其他位置出现的同一动词仍可正常识别。
 */
const VERB_BLOCKERS = ['过去', '去年', '去世', '进去', '出去', '回去', '下去', '上去', '去掉']

/** 纯量词宾语没有实际名词，丢弃以免生成「先不买个」「先不做一次」 */
const BARE_MEASURE_OBJECTS = ['个', '次', '下', '趟', '回', '一次', '一下', '一趟', '一回', '一杯', '一碗', '一份']

/** 动词前两个字内出现否定词，说明是「不做某事」的陈述，不是用户要决定动作 */
const NEGATION_PATTERN = /[不没别]/

const FALLBACK_PHRASES: QuickOutcomePhrases = {
  category: 'yesno',
  positive: '是',
  negative: '否',
  action: null,
}

/** 二选一连接词 */
const CHOICE_SEPARATOR = '还是'

/** 选项里出现这些词，说明句子不是干净的二选一，交给兜底更稳妥 */
const CHOICE_BAD_PART =
  /(还是|或者|要不要|该不该|应不应该|是否|是不是|值不值得|能不能|可不可以|会不会|但是|可是|不过|但又)/

// ---------------------------------------------------------------------------
// 矛盾意愿识别：用户用转折 / 并存连接词同时表达两个行动意愿。
// 保守策略：只在两侧都是可执行的正向动作短语时才提取，
//           否则走兜底，不擅自把「觉得贵」推断成「不买」。
// ---------------------------------------------------------------------------

/**
 * 冲突连接词，长度降序匹配（先长后短）。
 * 不含单字「但」，避免把「不但 / 非但」误拆成无意义短语。
 * 不含单字「可」，避免误伤「可以 / 可能」等。
 * 不含单字「又」在 STRONG_CONFLICT 里，仅参与拆分不单独短路。
 */
const CONFLICT_CONNECTORS: readonly string[] = [
  '可是又', '但是又', '不过又', '但又', '可又',
  '不过', '但是', '可是', '又',
]

/**
 * 强转折集合：用于「有转折但拆不出干净选项」时的安全兜底。
 * 不含「又」——单独一个「又」不能短路，否则「今天又想去健身了」会被错误降级。
 */
const STRONG_CONFLICT: readonly string[] = CONFLICT_CONNECTORS.filter((w) => w !== '又')

/** 递进结构前缀，显式排除；「不但…而且…」不是矛盾意愿 */
const PROGRESSIVE_PREFIX = /^(?:不但|非但|不仅)/

/** 意愿词前缀：剥掉后得到干净的动作短语 */
const WISH_PREFIX = /^(?:想再|想要|想|愿意|打算|准备|本来想|原本想)/

/** 右侧短语若命中这些 → 是评价 / 原因 / 状态，不是可执行选项 */
const REASON_PATTERN =
  /(觉得|感觉|有点|太|比较|因为|毕竟|主要是|其实|担心|怕|贵|花钱|省钱|累|麻烦|下雨|忙|困|没力气|不想动)/

/** 所有动作动词集合（跨类别合并），用于判断短语是否是可执行意愿 */
const ALL_ACTION_VERBS: readonly string[] = CATEGORY_RULES.flatMap((r) => r.verbs)

/**
 * 提取「A 还是 B」中的两个选项。
 * 只有两侧都干净、长度合理时才采用，否则返回 null 走原有逻辑。
 */
function extractChoice(text: string): { left: string; right: string } | null {
  const index = text.indexOf(CHOICE_SEPARATOR)
  if (index <= 0) return null
  const left = text.slice(0, index).trim()
  const right = text.slice(index + CHOICE_SEPARATOR.length).trim()
  const usable = (part: string) =>
    part.length > 0 && part.length <= MAX_OBJECT_LENGTH && !CHOICE_BAD_PART.test(part)
  return usable(left) && usable(right) ? { left, right } : null
}

/** 去掉开头的意愿词前缀，如「想」「打算」「准备」 */
function stripWishPrefix(phrase: string): string {
  return phrase.replace(WISH_PREFIX, '').trim()
}

/** 去掉开头的让步连词，如「虽然」「尽管」「虽说」——它们是转折标记的一部分，不是意愿本身 */
const CONCESSIVE_PREFIX = /^(?:虽然|尽管|虽说)/
function stripConcessivePrefix(phrase: string): string {
  return phrase.replace(CONCESSIVE_PREFIX, '').trim()
}

/** 提取短语开头或中间出现的时间词（用于时间一致性校验） */
function extractAnyTimePrefix(text: string): string {
  for (const p of TIME_PREFIXES) {
    if (text.includes(p)) return p
  }
  return ''
}

/**
 * 宾语里同时出现时间词与动作词，说明它是另一个分句（如「明天休息」），
 * 不是同一个动作的宾语，不能拼成一个 action。
 * 只认「时间词 + 动作词」，避免误伤「去明天的聚会」这类正常宾语。
 */
function objectHasSecondClause(object: string): boolean {
  if (!extractAnyTimePrefix(object)) return false
  return ALL_ACTION_VERBS.some((v) => object.includes(v))
}

/** 去掉短语开头的时间词（仅句首，避免误删短语中间的时间词） */
function stripLeadingTime(phrase: string): string {
  for (const p of TIME_PREFIXES) {
    if (phrase.startsWith(p)) {
      return phrase.slice(p.length).trim()
    }
  }
  return phrase
}

/** 去掉短语开头的语气副词「又」。连接词已在切分 leftRaw/rightRaw 时消耗，
 *  因此切分后句首残留的「又」是副词（表「再/也」），不是连接词；只剥句首，
 *  短语中间的「又」仍由 isCleanWish 拒绝（避免「想休息又想睡觉」被误纳）。 */
function stripLeadingAgain(phrase: string): string {
  return phrase.replace(/^又/, '').trim()
}

/** 判断剥掉前缀后的短语是否是干净、可执行的动作短语 */
function isCleanWish(phrase: string): boolean {
  if (phrase.length === 0 || phrase.length > MAX_OBJECT_LENGTH) return false
  // 以否定词开头：保守策略下不识别为选项（如「不想出门」「不去」）
  if (phrase.startsWith('不')) return false
  // 以并列副词开头（如「还想休息」「也想休息」）：不是干净的动作短语。
  // 本轮不剥离这些副词，直接拒绝，避免把「还想休息」当成第二个选项。
  if (/^[也还再]/.test(phrase)) return false
  // 不能残留疑问结构或连接词
  if (CHOICE_BAD_PART.test(phrase)) return false
  for (const w of CONFLICT_CONNECTORS) {
    if (phrase.includes(w)) return false
  }
  // 必须能命中已知动作词表
  return ALL_ACTION_VERBS.some((v) => phrase.includes(v))
}

/**
 * 找词在文本中第一个 index > 0 的出现位置。
 * 句首（index 0）的出现不算（如句首副词「又」），但会继续往后找后续出现，
 * 避免「又想健身又想休息」因句首的「又」而漏掉后面真正起连接作用的「又」。
 */
function firstPositiveIndex(text: string, word: string): number {
  let from = 0
  while (from < text.length) {
    const idx = text.indexOf(word, from)
    if (idx === -1) return -1
    if (idx > 0) return idx
    from = idx + 1
  }
  return -1
}

/** 判断文本是否以某个时间词结尾（用于识别「时间词 + 又」中的副词「又」） */
function endsWithTimePrefix(text: string): boolean {
  return TIME_PREFIXES.some((p) => text.endsWith(p))
}

/**
 * 找「又」第一个可作为冲突连接词的位置。
 * 句首（idx 0）的「又」是语气副词，跳过（保留 firstPositiveIndex 原有行为）；
 * 紧邻时间词之后的「又」（如「今天又想健身」中的「又」）也是语气副词，同样跳过；
 * 继续向后寻找后续真正起连接作用的「又」（如「今天又想健身又想休息」中后一个「又」）。
 * 只影响候选词「又」，不改变其他连接词的识别。
 */
function firstAgainConnectorIndex(text: string): number {
  let from = 0
  while (from < text.length) {
    const idx = text.indexOf('又', from)
    if (idx === -1) return -1
    if (idx > 0 && !endsWithTimePrefix(text.slice(0, idx))) return idx
    from = idx + 1
  }
  return -1
}

/**
 * 从含转折连接词的文本中提取两个并存的行动意愿。
 * 只有两侧都是干净、独立的动作短语时才返回，否则返回 null。
 */
function extractConflictingWishes(
  text: string,
  globalTimePrefix: string,
): { left: string; right: string; timePrefix: string } | null {
  // 递进结构显式排除（不是矛盾）
  if (PROGRESSIVE_PREFIX.test(text)) return null

  // 找最早出现的连接词；同位置时取更长（先长后短）。
  // 连接词必须在非句首位置（句首「又」是副词），用 firstPositiveIndex 跳过 idx 0 但继续找后续出现。
  // 候选词为「又」时额外跳过紧邻时间词之后的「又」（语气副词，见 firstAgainConnectorIndex），
  // 避免「今天又想健身」里的「又」被误判为连接词而错误切分（N6）。
  let hit: { word: string; index: number } | null = null
  for (const w of CONFLICT_CONNECTORS) {
    const idx = w === '又' ? firstAgainConnectorIndex(text) : firstPositiveIndex(text, w)
    if (idx === -1) continue
    if (!hit || idx < hit.index || (idx === hit.index && w.length > hit.word.length)) {
      hit = { word: w, index: idx }
    }
  }
  if (!hit) return null

  const leftRaw = text.slice(0, hit.index).trim()
  const rightRaw = text.slice(hit.index + hit.word.length).trim()

  // 右侧命中评价 / 原因 / 状态 → 拒绝
  if (REASON_PATTERN.test(rightRaw)) return null

  // 清理顺序：左侧先剥句首副词「又」（首轮逻辑，保留不动），两侧再
  // 让步连词 → 句首时间词 → 句首语气副词「又」→ 意愿前缀。
  // 连接词已在切分时消耗，切分后句首残留的「又」是副词不是连接词（如
  // 「今天又想休息」剥掉时间后露出「又」）；仅剥句首，短语中间的「又」
  // 仍由 isCleanWish 拒绝。时间一致性检查用的是下面清理前的
  // leftRaw/rightRaw，因此这里剥掉时间词不会让时间信息提前丢失。
  const left = stripWishPrefix(stripLeadingAgain(stripLeadingTime(stripConcessivePrefix(leftRaw.replace(/^又/, '')))))
  const right = stripWishPrefix(stripLeadingAgain(stripLeadingTime(stripConcessivePrefix(rightRaw))))

  // 两侧都必须是干净的动作短语
  if (!isCleanWish(left) || !isCleanWish(right)) return null

  // 左右完全相同（同义重复）→ 拒绝
  if (left === right) return null

  // 时间一致性：基于清理前的原始左右短语（leftRaw/rightRaw），避免时间信息提前丢失。
  const leftTime = extractAnyTimePrefix(leftRaw)
  const rightTime = extractAnyTimePrefix(rightRaw)
  let sharedTime = globalTimePrefix
  if (globalTimePrefix) {
    // 已有全局前缀：各侧的时间词只能是「没有」或「和前缀相同」
    if ((leftTime && leftTime !== globalTimePrefix) || (rightTime && rightTime !== globalTimePrefix)) {
      return null
    }
  } else {
    // 无全局前缀：两侧都出现时间词且不同 → 必须回退（不是同一个选择）；
    // 只有一侧出现时间词、另一侧没有不同时间词 → 另一侧继承该时间（同一语境）。
    if (leftTime && rightTime && leftTime !== rightTime) {
      return null
    }
    sharedTime = leftTime || rightTime || ''
  }

  return { left, right, timePrefix: sharedTime }
}

/** 统一全角字符、去标点与句末语气词 */
function normalizeQuestion(question: string): string {
  return question
    .replace(/[\uFF01-\uFF5E]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) - 0xfee0))
    .replace(/[？?！!。，,、；;：:"'“”‘’（）()【】[\]]/g, '')
    .replace(/\s+/g, '')
    .replace(/(吗|呢|吧|啊|呀|呗|哈|嘛)+$/, '')
    .trim()
}

/** 去掉「我想 / 请问 / 你觉得」等不影响动作识别的前缀 */
function stripPolitePrefix(text: string): string {
  return text.replace(POLITE_PREFIX, '')
}

/** 去掉「要不要 / 该不该」等疑问前缀 */
function stripQuestionPrefix(text: string): string {
  return text.replace(QUESTION_PREFIX, '')
}

/** 把「去不去 / 去还是不去」归一为「去」 */
function normalizeAbNotA(text: string): string {
  return text.replace(AB_OR_NOT_A, '$1').replace(AB_NOT_A, '$1')
}

/** 把「健不健身 / 跑不跑步 / 学习不学习」归一为动作词 */
function normalizeCompoundAbNotA(text: string): string {
  let out = text
  for (const { a, ab, action } of COMPOUND_AB_NOT_A) {
    out = out.split(`${ab}不${ab}`).join(action).split(`${a}不${ab}`).join(action)
  }
  return out
}

/** 提取开头的时间词，如「今天」「晚上」 */
function extractTimePrefix(text: string): { timePrefix: string; rest: string } {
  for (const prefix of TIME_PREFIXES) {
    if (text.startsWith(prefix)) {
      return { timePrefix: prefix, rest: text.slice(prefix.length) }
    }
  }
  return { timePrefix: '', rest: text }
}

/** 判断某位置是否被复合词占用（如「过去」中的「去」） */
function isBlockedAt(text: string, index: number, length: number): boolean {
  return VERB_BLOCKERS.some((blocker) => {
    let from = 0
    while (from < text.length) {
      const pos = text.indexOf(blocker, from)
      if (pos === -1) return false
      if (index < pos + blocker.length && pos < index + length) return true
      from = pos + 1
    }
    return false
  })
}

/** 判断动词前两个字内是否出现否定词（如「我不去」中的「去」） */
function isNegatedAt(text: string, index: number): boolean {
  return NEGATION_PATTERN.test(text.slice(Math.max(0, index - 2), index))
}

/**
 * 在候选动词中找出最先出现的可用位置；同位置时取更长的词。
 * 被复合词占用或被否定的位置会跳过，继续寻找同一动词的后续出现位置。
 */
function findVerb(text: string, verbs: readonly string[]): { verb: string; index: number } | null {
  let best: { verb: string; index: number } | null = null
  for (const verb of verbs) {
    let from = 0
    while (from <= text.length) {
      const index = text.indexOf(verb, from)
      if (index === -1) break
      if (!isBlockedAt(text, index, verb.length) && !isNegatedAt(text, index)) {
        if (!best || index < best.index || (index === best.index && verb.length > best.verb.length)) {
          best = { verb, index }
        }
        break
      }
      from = index + 1
    }
  }
  return best
}

/**
 * 根据问题生成一对正负表达（不涉及随机），便于测试、预览和复用。
 * 识别不可靠时返回「是 / 否」兜底。
 */
export function buildOutcomePhrases(question: string): QuickOutcomePhrases {
  let rest = normalizeQuestion(question)
  let timePrefix = ''
  /** 是否出现过疑问前缀（要不要 / 该不该…）；疑问句不是「两个并存意愿」的陈述 */
  let hadQuestionPrefix = false

  // 反复剥离前缀与时间词，兼容「我今天要不要去…」「今天要不要去…」等语序
  for (let round = 0; round < 3; round += 1) {
    const before = rest
    if (!hadQuestionPrefix && QUESTION_PREFIX.test(rest)) hadQuestionPrefix = true
    // 先处理双字动作（跑不跑步 → 跑），再处理单字 A 不 A
    rest = normalizeAbNotA(normalizeCompoundAbNotA(stripQuestionPrefix(stripPolitePrefix(rest))))
    if (!timePrefix) {
      const extracted = extractTimePrefix(rest)
      if (extracted.timePrefix) {
        timePrefix = extracted.timePrefix
        rest = extracted.rest
      }
    }
    if (rest === before) break
  }

  rest = normalizeAbNotA(normalizeCompoundAbNotA(stripQuestionPrefix(rest)))

  // 矛盾意愿：两侧都是可执行动作短语时直接返回二选一。
  // 放在 startsWith('不') 之前，兼容「不想出门，但是又想出去玩」这类倒序表达。
  // 放在 extractChoice 之前，避免转折从句被「还是」抢走。
  // 疑问前缀（要不要 / 该不该…）本身不是两个并存意愿的陈述，不参与矛盾提取。
  const conflict = hadQuestionPrefix ? null : extractConflictingWishes(rest, timePrefix)
  if (conflict) {
    // globalTimePrefix 为空时，用推断出的共享时间（单边时间继承）；否则沿用全局前缀。
    const tp = conflict.timePrefix || timePrefix
    return {
      category: 'choice',
      positive: `${tp}${conflict.left}`.trim(),
      negative: `${tp}${conflict.right}`.trim(),
      action: conflict.left,
      negativeAction: conflict.right,
    }
  }

  // 有强转折连接词但拆不出干净选项 → 安全兜底，不让句子继续流入动词规则。
  // 这样「买这个但是又觉得有点贵」不会被拼出荒谬的宾语。
  if (STRONG_CONFLICT.some((w) => rest.includes(w))) {
    return FALLBACK_PHRASES
  }

  // 句中出现可作连接词的「又」（非句首、非时间词后）却没能干净拆出两侧
  // （如「想健身又有点累」）→ 同样兜底，避免残句进入 CATEGORY_RULES 拼出错误动作。
  if (firstAgainConnectorIndex(rest) !== -1) {
    return FALLBACK_PHRASES
  }

  // 递进结构（不但 / 非但 / 不仅…）或裸「而且」：不是可二选一的矛盾，安全回退，
  // 避免「非但想买而且还想吃」「想健身而且想跑步」流入 CATEGORY 拼出荒谬 action。
  if (PROGRESSIVE_PREFIX.test(rest) || rest.includes('而且')) {
    return FALLBACK_PHRASES
  }
  // 非句首出现「又想 / 又想要 / 又打算 / 又准备 / 又愿意」：是多个意愿之间的连接词。
  // 能走到这里说明 extractConflictingWishes 没能干净拆解，安全回退，
  // 不让残留的「又想」拼进 action。句首单独的「又想健身了」不命中（slice(1) 排除了 index 0）。
  if (/又(?:想|想要|打算|准备|愿意)/.test(rest.slice(1))) {
    return FALLBACK_PHRASES
  }

  // 空问题或以否定词开头的问题，不做动作拼接；单字动词（如「跑」「买」）允许保留
  if (rest.length === 0 || rest.startsWith('不')) {
    return FALLBACK_PHRASES
  }

  // 用户明确给出两个选项时，结果只能二选一，保留原表达
  const choice = extractChoice(rest)
  if (choice) {
    return {
      category: 'choice',
      positive: choice.left,
      negative: choice.right,
      action: choice.left,
      negativeAction: choice.right,
    }
  }

  for (const rule of CATEGORY_RULES) {
    const matched = findVerb(rest, rule.verbs)
    if (!matched) continue

    let object = rest.slice(matched.index + matched.verb.length).trim()

    // 宾语里残留「不 / 没 / 又 / 但 / 却 / 还是 / 或者」、第二个意愿标记「想」，
    // 或出现「时间词 + 动作词」的第二个分句，说明问题结构复杂，
    // 回退兜底更稳妥，避免「今天健身今天想休息」被拼成一个错误 action。
    // 注意：这里只判断动词之后的宾语，不在原句任意位置匹配这些字。
    if (
      object.includes('不') ||
      object.includes('没') ||
      object.includes('又') ||
      object.includes('但') ||
      object.includes('却') ||
      objectHasSecondClause(object) ||
      object.includes('还是') ||
      object.includes('或者') ||
      object.includes('想')
    ) {
      return FALLBACK_PHRASES
    }
    // 纯量词宾语没有实际内容，丢弃后只用动词表达
    if (BARE_MEASURE_OBJECTS.includes(object)) {
      object = ''
    }
    // 宾语以动词开头（如「看看」）会造成重复，只保留动词本身
    if (object.startsWith(matched.verb)) {
      object = ''
    }
    if (object.length > MAX_OBJECT_LENGTH) {
      object = ''
    }

    const action = `${matched.verb}${object}`
    return {
      category: rule.category,
      positive: `${timePrefix}${action}`,
      negative: `${timePrefix}先不${action}`,
      action,
    }
  }

  return FALLBACK_PHRASES
}

/**
 * 产生一次随机决定。
 * 随机只决定方向，结果文案来自 buildOutcomePhrases，因此永远与问题对应。
 */
export function createQuickOutcome(
  question: string,
  options: QuickOutcomeOptions = {},
): QuickOutcome {
  const random = options.random ?? Math.random
  const phrases = buildOutcomePhrases(question)
  const kind: QuickOutcomeKind = random() < 0.5 ? 'yes' : 'no'

  return {
    kind,
    text: kind === 'yes' ? phrases.positive : phrases.negative,
    category: phrases.category,
    action: kind === 'yes' ? phrases.action : (phrases.negativeAction ?? phrases.action),
  }
}
