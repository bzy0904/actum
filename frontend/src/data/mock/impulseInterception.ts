/**
 * 冲动拦截模式的 Mock 数据工厂。
 *
 * 设计原则：
 * 1. 动机只是“可能的推测”，不做心理测评，不贴标签，允许用户不认同。
 * 2. 成本必须区分已知与未知：用户没给价格、时间等信息时标注“尚未明确”，不编造数值。
 * 3. 只输出与当前场景相关的成本维度，不强行凑满五项。
 * 4. 冷静期建议随时长依据变化，不统一给 3 天或 7 天；不做真实计时。
 * 5. 文案不否定用户、不劝说“必须放弃”，最终行动由用户自主选择。
 * 6. 全部为演示数据，isMock 固定 true。
 *
 * 接入真实 AI 时，本文件可整体替换为 API 调用 + 字段转换；业务组件不受影响。
 */

import type {
  CoolingPeriod,
  ImpulseAlternative,
  ImpulseCostItem,
  ImpulseInterceptionResult,
} from '../../types/impulseInterception'

/** 动机推测的固定免责提示 */
const MOTIVE_NOTE =
  '以上只是根据你的描述做出的可能推测，不是心理测评结论。如果你不认同，可以直接跳过。'

// ---------------------------------------------------------------------------
// 通用小工具
// ---------------------------------------------------------------------------

function normalize(text: string): string {
  return text.trim().toLowerCase()
}

function containsAny(text: string, keywords: string[]): boolean {
  const t = normalize(text)
  return keywords.some((k) => t.includes(k))
}

/** 用户描述里是否出现过金额（带单位或四位数以上） */
function hasAmount(text: string): boolean {
  return /(?:\d+(?:\.\d+)?\s*(?:元|块|万|千|k|K|美元|刀))|(?:\d{4,})/.test(text)
}

/** 提取用户提到的金额原文，仅在 hasAmount 为 true 时使用 */
function extractAmount(text: string): string {
  const match = text.match(/\d+(?:\.\d+)?\s*(?:元|块|万|千|k|K|美元|刀)?/)
  return match ? match[0].trim() : ''
}

function knownCost(
  key: ImpulseCostItem['key'],
  label: string,
  detail: string,
): ImpulseCostItem {
  return { key, label, status: 'known', detail, toVerify: null }
}

function unknownCost(
  key: ImpulseCostItem['key'],
  label: string,
  toVerify: string,
): ImpulseCostItem {
  return { key, label, status: 'unknown', detail: null, toVerify }
}

function alt(
  id: string,
  title: string,
  description: string,
  validationSignal: string,
): ImpulseAlternative {
  return { id, title, description, validationSignal }
}

function cooling(
  days: number,
  rationale: string,
  duringPeriod: string[],
  revisitConditions: string[],
): CoolingPeriod {
  return { suggestedDays: days, rationale, duringPeriod, revisitConditions }
}

/** 场景内容的公共字段由工厂补齐，避免每个场景重复 */
type SceneContent = Omit<
  ImpulseInterceptionResult,
  'mode' | 'motivesNote' | 'needsClarification' | 'clarifyingQuestion' | 'isMock'
>

function buildResult(content: SceneContent): ImpulseInterceptionResult {
  return {
    mode: 'impulse',
    motivesNote: MOTIVE_NOTE,
    needsClarification: false,
    clarifyingQuestion: null,
    isMock: true,
    ...content,
  }
}

// ---------------------------------------------------------------------------
// 场景定义
// ---------------------------------------------------------------------------

interface Scene {
  match: (question: string, supplement: string) => boolean
  resolve: (question: string, supplement: string) => ImpulseInterceptionResult
}

/** 场景 1：重大财务承诺（借钱、贷款、投资、创业、加盟）—— 成本重、专业性要求高 */
const majorFinanceScene: Scene = {
  match: (q) =>
    containsAny(q, ['借钱', '贷款', '借款', '投资', '创业', '加盟', '理财', '炒股', '基金']),
  resolve: (question) => {
    const economic = hasAmount(question)
      ? knownCost(
          'economic',
          '经济成本',
          `你提到了金额（${extractAmount(question)}），建议再核对总投入、后续追加资金和回本周期。`,
        )
      : unknownCost(
          'economic',
          '经济成本',
          '总投入、后续追加资金、回本周期都还没有明确，这几项会直接决定风险大小。',
        )

    return buildResult({
      acknowledgement:
        '能理解你想抓住这个机会。这类决定涉及的钱和后续影响通常比较大，值得多花一点时间把信息补齐。',
      motiveSummary: '从描述来看，推动你行动的可能不只是收益预期，也包括不想错过机会的紧迫感。',
      motives: [
        {
          id: 'm-finance-1',
          statement: '你可能更看重这次机会带来的长期回报，而不是当下的花费。',
          basis: '你描述的行动指向一个较大的投入，通常会伴随对回报的期待。',
        },
        {
          id: 'm-finance-2',
          statement: '外界的时间压力（比如“现在不上车就晚了”）也许在推动你的决定。',
          basis: '重大投入类决定常伴随限时、名额等外部信号。',
        },
      ],
      costs: [
        economic,
        knownCost(
          'reversibility',
          '可逆性',
          '这类投入通常难以短期撤回，一旦开始，退出成本会随时间上升。',
        ),
        knownCost(
          'failure',
          '失败后果',
          '除了本金损失，还可能牵连家庭现金流和后续几年的大额安排。',
        ),
        unknownCost(
          'time',
          '时间成本',
          '你需要投入多少精力、持续多久，目前还没有明确说明。',
        ),
      ],
      unknowns: [
        '这笔钱占你可支配资金的比例',
        '最坏情况发生时，你的生活可以承受多久',
        '是否有独立于推荐方的第三方意见',
      ],
      alternatives: [
        alt(
          'a-finance-1',
          '先做小额或模拟验证',
          '用一笔即使全部损失也不影响生活的金额，先验证你对这件事的判断和承受力。',
          '经历一次完整周期后，你是否仍然认可原来的预期。',
        ),
        alt(
          'a-finance-2',
          '先找独立第三方核对',
          '向不拿佣金、不参与分成的专业人士或可信的朋友完整说明方案，请对方指出漏洞。',
          '对方能否说出至少两个你没考虑到的风险点。',
        ),
      ],
      coolingPeriod: cooling(
        30,
        '这类决定金额大、可逆性低，需要留出足够时间补齐信息并咨询独立意见，因此建议的冷静期明显长于日常消费。',
        [
          '把总投入、追加投入、回本周期写成一张纸，尽量用具体数字。',
          '分别向两位独立于推荐方的人说明方案，记录他们的疑问。',
          '假设这笔钱全部损失，写下对家庭现金流的影响。',
        ],
        [
          '上面的数字都能落纸，且最坏情况不影响基本生活。',
          '你能用自己的话解释这个方案靠什么赚钱、风险在哪里。',
          '独立第三方的意见已经核对，而不是只听过推荐方的说法。',
        ],
      ),
    })
  },
}

/** 场景 2：高价课程 / 培训 / 证书班 */
const courseScene: Scene = {
  match: (q) =>
    containsAny(q, ['课程', '训练营', '报班', '培训班', '证书', '网课', '私教', '考研课', '留学中介']),
  resolve: (question) => {
    const economic = hasAmount(question)
      ? knownCost(
          'economic',
          '经济成本',
          `你提到了金额（${extractAmount(question)}），建议再确认是否包含教材、考试和后续续费。`,
        )
      : unknownCost(
          'economic',
          '经济成本',
          '课程总价、是否分期、后续是否有材料费或续费，都还没有明确。',
        )

    return buildResult({
      acknowledgement:
        '想通过系统学习来改变现状，这个动机本身很值得认真对待。先花几分钟核对投入和回报，能帮你判断它是不是当下最合适的方式。',
      motiveSummary: '推动你报名的，可能是对能力提升的期待，也可能是对现状的焦虑或对错过窗口的担心。',
      motives: [
        {
          id: 'm-course-1',
          statement: '你可能希望用一次系统投入，解决长期存在的能力短板。',
          basis: '你把行动指向了“课程/培训”这类系统学习方式。',
        },
        {
          id: 'm-course-2',
          statement: '限时优惠或“名额有限”的说法，可能放大了此刻的紧迫感。',
          basis: '高价课程常通过截止时间推动决策。',
        },
      ],
      costs: [
        economic,
        unknownCost(
          'time',
          '时间成本',
          '每周需要投入多少小时、持续几周，以及能否和现有安排错开，还没有明确。',
        ),
        knownCost(
          'reversibility',
          '可逆性',
          '多数课程支持试听或短期退费，具体以平台规则为准；超过期限后通常难以退。',
        ),
        unknownCost(
          'failure',
          '失败后果',
          '如果课程没学完或效果不及预期，损失如何计算，目前还不清楚。',
        ),
      ],
      unknowns: ['每周可稳定投入的学习时间', '课程的实际交付形式与往期学员反馈', '退费与更换班次的具体规则'],
      alternatives: [
        alt(
          'a-course-1',
          '先试听或试学',
          '利用免费试听、公开课或七天试学期，先体验真实的上课节奏和作业量。',
          '试学期间你能否按课程节奏完成至少两次完整作业。',
        ),
        alt(
          'a-course-2',
          '先设预算与时间上限',
          '给自己定一个金额上限和每周小时数上限，只有课程同时满足两个条件才考虑报名。',
          '在不压缩睡眠和工作的前提下，你是否真的排得出这些时间。',
        ),
      ],
      coolingPeriod: cooling(
        7,
        '这类投入金额中等偏高、通常有试听和退费窗口，可逆性尚可，因此建议一周左右的冷静期，够走完试学和退费规则核对。',
        [
          '完成一次试听，记录真实感受而不是宣传页描述。',
          '把每周可投入的小时数写下来，对照课程安排。',
          '读完退费条款，确认最晚可退时间和条件。',
        ],
        [
          '试听后你仍然愿意按课程节奏投入。',
          '预算和每周时间都能落纸且不影响基本生活。',
          '退费规则已经看清，最坏情况可以接受。',
        ],
      ),
    })
  },
}

/** 场景 3：日常冲动消费 */
const shoppingScene: Scene = {
  match: (q) =>
    containsAny(q, ['买', '下单', '购物', '换手机', '换电脑', '买设备', '剁手', '入手', '抢购']),
  resolve: (question) => {
    const economic = hasAmount(question)
      ? knownCost(
          'economic',
          '经济成本',
          `你提到了金额（${extractAmount(question)}），建议再确认是否还有配件、保修等附加花费。`,
        )
      : unknownCost(
          'economic',
          '经济成本',
          '具体价格和附加花费还没有明确，建议先写下完整到手价。',
        )

    return buildResult({
      acknowledgement:
        '喜欢一件东西、想马上拥有它，是很自然的反应。先看看它在你生活里的实际位置，再决定要不要现在买，也不耽误什么。',
      motiveSummary: '推动你下单的，可能是真实的使用需求，也可能是当下的情绪或对优惠的敏感。',
      motives: [
        {
          id: 'm-shop-1',
          statement: '这件东西可能确实能解决你最近反复遇到的一个具体问题。',
          basis: '你把行动指向了具体的购买对象。',
        },
        {
          id: 'm-shop-2',
          statement: '折扣或“快没了”的提示，也许让这次购买显得比实际更紧急。',
          basis: '促销类信息常放大即时决策的冲动。',
        },
      ],
      costs: [
        economic,
        knownCost(
          'reversibility',
          '可逆性',
          '多数商品支持七天无理由退换，具体以平台规则为准；拆封或定制商品可能例外。',
        ),
        unknownCost(
          'opportunity',
          '机会成本',
          '这笔钱如果不花在这里，原本是否有更需要的用途，目前没有说明。',
        ),
      ],
      unknowns: ['过去一个月你实际需要它的次数', '家里是否已有可替代的物品', '退换货的具体条件'],
      alternatives: [
        alt(
          'a-shop-1',
          '先放进清单观察几天',
          '把商品加入收藏或清单，记录这几天里你真正想起它的次数。',
          '一周后你仍然能说出至少三个具体使用场景。',
        ),
        alt(
          'a-shop-2',
          '先确认现有替代品',
          '检查家里是否已有能满足同样需求的东西，或能否借用、租用。',
          '现有物品确实无法覆盖你的使用场景。',
        ),
      ],
      coolingPeriod: cooling(
        3,
        '日用品类金额通常不高、退换相对容易，可逆性较好，三天足够区分“真的需要”和“当时想要”。',
        ['把商品加入清单但不付款。', '记录三天里想起它的次数和使用场景。', '核对家里已有的替代品。'],
        ['三天后仍能说出具体使用场景。', '完整到手价在预算之内。', '没有更紧急的用途需要这笔钱。'],
      ),
    })
  },
}

/** 场景 4：辞职 / 转行 / 裸辞 */
const careerScene: Scene = {
  match: (q) =>
    containsAny(q, ['辞职', '裸辞', '离职', '转行', '换工作', '跳槽', '不干了']),
  resolve: (question) => {
    const economic = hasAmount(question)
      ? knownCost(
          'economic',
          '经济成本',
          `你提到了金额（${extractAmount(question)}），建议再核对这笔缓冲能覆盖几个月固定开销。`,
        )
      : unknownCost(
          'economic',
          '经济成本',
          '你的现金缓冲能覆盖几个月固定开销，目前还没有明确。',
        )

    return buildResult({
      acknowledgement:
        '想离开一个让你持续消耗的环境，这个念头值得被认真对待，而不是被简单劝住或鼓励。先把代价看清楚，你的选择会更踏实。',
      motiveSummary: '推动你离开的，可能是长期积累的消耗，也可能是最近某件具体的事点燃了情绪。',
      motives: [
        {
          id: 'm-career-1',
          statement: '你可能已经忍受了一段时间的状态，而不是只因为某一天心情不好。',
          basis: '你直接指向了“离开当前工作”这个行动。',
        },
        {
          id: 'm-career-2',
          statement: '对下一步的想象，也许暂时比现实更清晰，这会让离开显得更有吸引力。',
          basis: '职业切换的冲动常伴随对新方向的期待。',
        },
      ],
      costs: [
        economic,
        knownCost(
          'time',
          '时间成本',
          '从离职到下一份稳定收入之间通常有数周到数月空档，这段时间需要提前安排。',
        ),
        knownCost(
          'reversibility',
          '可逆性',
          '离职本身基本不可逆，原岗位和团队关系很难完全恢复。',
        ),
        unknownCost(
          'opportunity',
          '机会成本',
          '留下来可能获得的晋升、项目或积累，目前没有对应信息。',
        ),
        knownCost(
          'failure',
          '失败后果',
          '如果新方向不顺利，重新找工作的周期和收入落差需要提前计入。',
        ),
      ],
      unknowns: ['现金缓冲能覆盖几个月固定开销', '新方向是否已有具体机会或验证', '社保、合同与竞业相关约束'],
      alternatives: [
        alt(
          'a-career-1',
          '先不动，用业余时间验证新方向',
          '保留现有收入，用下班和周末时间接触目标行业，做一个小项目或接一次真实需求。',
          '连续四周你都能稳定投入，且没有明显厌恶这个方向。',
        ),
        alt(
          'a-career-2',
          '先谈清现状再决定',
          '把最消耗你的三件事写下来，尝试和上级沟通其中一件，观察是否有变化空间。',
          '沟通后一个月内，至少有一件消耗明显减轻。',
        ),
      ],
      coolingPeriod: cooling(
        14,
        '辞职可逆性低、直接影响收入，但多数情况下不必当天决定，两周足够核对现金缓冲并做一次真实接触。',
        [
          '算清现金缓冲能覆盖几个月固定开销。',
          '用业余时间完成一次与新方向有关的真实小任务。',
          '把最消耗你的三件事写下来，区分“环境问题”和“阶段情绪”。',
        ],
        [
          '缓冲至少覆盖三到六个月固定开销。',
          '新方向已经有过一次真实接触，而不是只靠想象。',
          '你仍然愿意离开，且能说出离开后前三个月的具体安排。',
        ],
      ),
    })
  },
}

/** 场景 5：情绪驱动的关系行动（分手、发消息、拉黑） */
const relationshipScene: Scene = {
  match: (q) =>
    containsAny(q, ['分手', '复合', '拉黑', '删好友', '发消息', '摊牌', '吵架', '离婚', '表白']),
  resolve: () =>
    buildResult({
      acknowledgement:
        '在关系里感到委屈或失望时，想立刻做点什么让局面改变，这很正常。先让情绪落一落，你的表达会更有分量。',
      motiveSummary: '推动你此刻行动的，可能是积累已久的失望，也可能是刚刚发生的一件事带来的情绪。',
      motives: [
        {
          id: 'm-rel-1',
          statement: '你可能希望用一次明确行动，让对方真正看到你的感受。',
          basis: '你指向的是关系中的一次关键动作或表态。',
        },
        {
          id: 'm-rel-2',
          statement: '此刻的情绪浓度可能高于你平时的判断，这会放大“马上解决”的冲动。',
          basis: '关系类行动常在情绪高点被触发。',
        },
      ],
      costs: [
        knownCost(
          'reversibility',
          '可逆性',
          '说出口的话和做出的表态很难收回，即使关系修复，痕迹也可能长期存在。',
        ),
        unknownCost(
          'failure',
          '失败后果',
          '这次行动最坏会导致什么结果，以及你是否准备好承担，目前还没有说明。',
        ),
        unknownCost(
          'opportunity',
          '机会成本',
          '如果先等一段时间再谈，是否可能得到更好的沟通结果，还不确定。',
        ),
      ],
      unknowns: ['这次情绪是刚发生的，还是积累已久', '你真正想要的结果是结束关系还是被理解', '对方目前的状态是否适合沟通'],
      alternatives: [
        alt(
          'a-rel-1',
          '先写下来，不发送',
          '把想说的话完整写在备忘录里，当作情绪出口，先不发给对方。',
          '第二天重读时，你仍然认可里面的主要表达。',
        ),
        alt(
          'a-rel-2',
          '先明确自己想要的结果',
          '写下你希望这次沟通达成什么：结束、修复、还是被听见。不同目标对应不同说法。',
          '你能用一句话说清目标，且不依赖对方的即时反应。',
        ),
      ],
      coolingPeriod: cooling(
        3,
        '关系类行动几乎不涉及经济成本，但话语不可逆、情绪浓度高，三天足够让情绪回落一次，又不至于拖成长期回避。',
        ['把想说的话写进备忘录，先不发送。', '记录这次情绪是刚发生还是积累已久。', '想清楚你真正想要的结果。'],
        ['重读时仍然认可主要表达。', '你能说清目标是结束、修复还是被理解。', '不再主要依靠“立刻得到回应”来缓解情绪。'],
      ),
    }),
}

/** 场景 6：害怕错过 / 限时紧迫 */
const fomoScene: Scene = {
  match: (q) =>
    containsAny(q, ['限时', '最后', '名额', '错过', '来不及', '别人都', '大家都在', '涨价前', '截止']),
  resolve: (question) => {
    const economic = hasAmount(question)
      ? knownCost(
          'economic',
          '经济成本',
          `你提到了金额（${extractAmount(question)}），建议确认这个价格和平时相比的实际差额。`,
        )
      : unknownCost(
          'economic',
          '经济成本',
          '具体金额和优惠的实际差额还没有明确，建议先把这两个数字写下来。',
        )

    return buildResult({
      acknowledgement:
        '担心错过一个看起来不错的机会，是很真实的感受。先把“机会本身”和“截止时间带来的压力”分开看，判断会清楚很多。',
      motiveSummary: '推动你此刻行动的，可能有一半来自机会本身，另一半来自截止时间制造的紧迫感。',
      motives: [
        {
          id: 'm-fomo-1',
          statement: '这个机会可能确实和你的目标相关，而不只是营销话术。',
          basis: '你提到了限时或名额这类外部信号。',
        },
        {
          id: 'm-fomo-2',
          statement: '“别人都在做”或“错过就没有”的说法，也许在替你做一部分决定。',
          basis: '稀缺感和从众感会显著提高即时行动意愿。',
        },
      ],
      costs: [
        economic,
        unknownCost(
          'opportunity',
          '机会成本',
          '如果这次不参加，是否还有同类机会、代价差多少，目前没有说明。',
        ),
        knownCost(
          'reversibility',
          '可逆性',
          '因紧迫感做出的决定，往往在冷静后才发现并不适合自己，而付款或承诺可能已经生效。',
        ),
      ],
      unknowns: ['优惠前后的真实价差', '这个机会和你当前目标的关联程度', '同类机会出现的频率'],
      alternatives: [
        alt(
          'a-fomo-1',
          '先核对真实价差',
          '查一下同类产品或往期价格，确认优惠幅度是否真的值得现在决定。',
          '价差在你的预算里是否占决定性比重。',
        ),
        alt(
          'a-fomo-2',
          '先问自己“没有截止时间还会买吗”',
          '假设这个优惠明天仍然有效，你还会不会做同样的选择。',
          '去掉时间压力后，你的答案是否一致。',
        ),
      ],
      coolingPeriod: cooling(
        2,
        '紧迫感本身是这次决策的主要干扰项，不需要很长冷静期，两天足够验证优惠是否真实、需求是否独立于截止时间。',
        ['查同类产品或往期价格。', '写下“如果没有截止时间我还会不会选”。', '确认这个机会和当前目标的关联。'],
        ['价差确实重要，且需求不依赖截止时间。', '去掉时间压力后答案不变。', '你能量化这次投入对预算的影响。'],
      ),
    })
  },
}

/** 场景 7：信息不足 —— 只给一个关键问题，不硬凑分析 */
const clarificationScene: Scene = {
  match: (q) => {
    const trimmed = q.trim()
    if (trimmed.length <= 8) return true
    if (/(想|要|该).{0,4}(买|去|做|换|辞|分)/.test(trimmed) && trimmed.length <= 12) return true
    return false
  },
  resolve: (question, supplement) => {
    if (supplement && supplement.trim().length > 0) {
      const merged = `${question}（补充：${supplement.trim()}）`
      const nextScene = scenesWithoutClarification.find((s) => s.match(merged, supplement))
      if (nextScene) {
        return nextScene.resolve(merged, supplement)
      }
      // 补充后仍未命中：给通用框架，不再二次澄清
      return fallbackScene.resolve(merged, supplement)
    }
    return {
      mode: 'impulse',
      acknowledgement: '',
      motiveSummary: '',
      motives: [],
      motivesNote: MOTIVE_NOTE,
      costs: [],
      unknowns: [],
      alternatives: [],
      coolingPeriod: {
        suggestedDays: 0,
        rationale: '',
        duringPeriod: [],
        revisitConditions: [],
      },
      needsClarification: true,
      clarifyingQuestion: `关于“${question}”，能再具体一点吗？比如你想做的具体是什么、大概涉及多少钱或多少时间、现在为什么想马上行动？`,
      isMock: true,
    }
  },
}

/** 场景 8：通用兜底 */
const fallbackScene: Scene = {
  match: () => true,
  resolve: (question) =>
    buildResult({
      acknowledgement: `你提到“${question}”，想马上行动的心情可以理解。先把代价和可选项过一遍，再决定也不迟。`,
      motiveSummary: '从描述来看，推动你行动的既有对结果的期待，也可能有不想继续等待的疲惫感。',
      motives: [
        {
          id: 'm-general-1',
          statement: '你可能希望通过这次行动，让一个悬而未决的状态尽快结束。',
          basis: '“马上行动”的表述通常伴随对确定性的期待。',
        },
        {
          id: 'm-general-2',
          statement: '当下的情绪或外部提醒，也许让这件事显得比平时更需要立刻决定。',
          basis: '即时冲动常由具体事件或时间压力触发。',
        },
      ],
      costs: [
        unknownCost('economic', '经济成本', '这件事大概要花多少钱，目前还没有明确。'),
        unknownCost('time', '时间成本', '需要投入多少时间、持续多久，目前还没有明确。'),
        knownCost(
          'reversibility',
          '可逆性',
          '行动一旦开始，通常需要额外成本才能撤回，具体取决于这件事的性质。',
        ),
      ],
      unknowns: ['具体花费与时间投入', '最坏情况下的后果', '是否有成本更低的替代做法'],
      alternatives: [
        alt(
          'a-general-1',
          '先做最小规模尝试',
          '用最低成本、最短时间先做一次小规模验证，而不是一次性全部投入。',
          '小规模尝试的结果是否支持你继续。',
        ),
        alt(
          'a-general-2',
          '先补齐关键信息',
          '把花费、时间、最坏后果三个数字或事实写下来，再回来看这个决定。',
          '信息补齐后，你的判断是否发生了变化。',
        ),
      ],
      coolingPeriod: cooling(
        5,
        '这是一次通用建议：信息还不完整，无法判断可逆性高低，五天足够补齐关键信息，又不至于让机会明显流失。',
        ['把花费、时间、最坏后果各写一条。', '做一次最低成本的小规模尝试。', '记录这几天里想法是否反复变化。'],
        ['关键信息已经补齐并落纸。', '小规模尝试的结果支持继续。', '你仍然愿意承担最坏后果。'],
      ),
    }),
}

/** 不含澄清场景的列表，供补充信息后二次匹配 */
const scenesWithoutClarification: Scene[] = [
  majorFinanceScene,
  courseScene,
  careerScene,
  relationshipScene,
  fomoScene,
  shoppingScene,
  fallbackScene,
]

// 注册顺序：重大财务优先，其次特定场景，最后澄清与兜底
const scenes: Scene[] = [
  majorFinanceScene,
  courseScene,
  careerScene,
  relationshipScene,
  fomoScene,
  shoppingScene,
  clarificationScene,
  fallbackScene,
]

// ---------------------------------------------------------------------------
// 对外暴露的工厂函数
// ---------------------------------------------------------------------------

/**
 * 根据用户问题生成 Mock 冲动拦截结果。
 *
 * @param question   用户的原始问题（来自首页 query.q）
 * @param supplement 澄清后的补充回答；首次调用传空字符串
 * @param latencyMs  模拟等待时间，默认 500ms
 */
export function mockImpulseInterception(
  question: string,
  supplement = '',
  latencyMs = 500,
): Promise<ImpulseInterceptionResult> {
  return new Promise((resolve) => {
    setTimeout(() => {
      const scene = scenes.find((s) => s.match(question, supplement))
      resolve(scene!.resolve(question, supplement))
    }, latencyMs)
  })
}
