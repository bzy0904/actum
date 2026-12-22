/**
 * 深度抉择模式的 Mock 对话数据。
 *
 * 设计原则：
 * 1. 先复述理解，再每轮只问一个最有价值的问题；
 * 2. 覆盖升学学习、职业选择、关系取舍、高风险边界与通用场景；
 * 3. 总结内容与场景一致，包含倾向、理由、不确定性、下一步与阶段性方案；
 * 4. 全部为演示数据，isMock 固定 true，不做任何持久化。
 *
 * 接入真实 AI 时，本文件可整体替换为 API 调用 + snake_case → camelCase 转换；
 * 业务组件不受影响。
 */

import type { DeepMessage, DeepReply, DeepSummary } from '../../types/deepTalk'

interface Scene {
  /** 场景匹配函数：只看用户最初的问题，保证整段对话场景稳定 */
  match: (question: string) => boolean
  /** 复述理解，不评判对错 */
  restatement: string
  /** 每轮只问一个问题；第 1 题随开场消息一起给出 */
  questions: string[]
  summary: DeepSummary
}

/** 把用户问题转为小写，便于匹配 */
function normalize(text: string): string {
  return text.trim().toLowerCase()
}

/** 小工具：判断问题是否包含任一关键词 */
function containsAny(question: string, keywords: string[]): boolean {
  const q = normalize(question)
  return keywords.some((k) => q.includes(k))
}

function delay(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms))
}

let messageSeq = 0

function nextMessageId(role: DeepMessage['role']): string {
  messageSeq += 1
  return `${role}-${messageSeq}`
}

function buildMessage(role: DeepMessage['role'], content: string, round: number): DeepMessage {
  return {
    id: nextMessageId(role),
    role,
    content,
    round,
  }
}

// ---------------------------------------------------------------------------
// 典型场景定义
// ---------------------------------------------------------------------------

/** 场景 1：升学 / 学习 / 考试 */
const studyScene: Scene = {
  match: (q) =>
    containsAny(q, ['考研', '考公', '考证', '考试', '留学', '读研', '升学', '跨专业', '学习']),
  restatement:
    '我先把你的意思复述一遍：你在考虑一件和升学、学习有关的选择，一边希望方向更明确，一边又担心投入之后没有回报。我们先不急着下结论。',
  questions: [
    '如果暂时不考虑别人的期待，你希望这件事在一年后为你带来什么？可以是一件具体的收获，也可以是一种状态。',
    '你现在能稳定投入的时间与精力大概是多少？这会直接影响方案能不能持续。',
    '如果只能保留一个最重要的限制条件（时间、金钱、家人期待、身体状态），你会选哪个？',
  ],
  summary: {
    tendency: '先按“小步验证、保留退路”的方向推进，比一次性押上全部更稳。',
    reasons: [
      '你的不确定主要集中在投入回报，而不是完全不想做。',
      '小规模尝试能让你用真实感受替代想象，减少反复纠结。',
    ],
    uncertainties: [
      '长期投入的可持续性，还需要看接下来几周的实际状态。',
      '外部条件（时间、金钱、家人支持）可能发生变化。',
    ],
    nextSteps: [
      '把目标拆成 30 天内可以完成的一件小事，并写进日程。',
      '每周留 10 分钟记录一次：这件事让你更有能量，还是更消耗？',
    ],
    stagedPlan:
      '先给自己 30 天做小规模尝试：固定每周投入 6–8 小时，30 天后只回答一个问题——愿不愿意继续扩大投入。',
  },
}

/** 场景 2：职业 / 工作选择 */
const careerScene: Scene = {
  match: (q) =>
    containsAny(q, ['跳槽', '辞职', '转行', '换工作', '换行业', 'offer', '职业', '工作', '实习']),
  restatement:
    '我先把你的意思复述一遍：你在考虑一次和职业有关的选择，既看到新方向的可能，也担心换过去之后不如现在。我们先把关键点理出来。',
  questions: [
    '这个选择里，你最想改变的是什么——收入、成长空间、工作内容，还是关系与环境？',
    '如果新方向在前六个月收入或稳定性下降，你能承受的底线大概在哪里？',
    '有没有一个成本更低的试探方式，比如兼职、内部转岗或短期项目？',
  ],
  summary: {
    tendency: '先做低成本试探，再决定是否彻底切换；不把“离开现在”当成唯一出路。',
    reasons: [
      '你关心的不只是收入，还有成长与工作内容。',
      '在信息不足时直接切换，代价往往高于先试探。',
    ],
    uncertainties: [
      '新方向的真实工作状态，可能和你现在了解到的不一样。',
      '家庭与现金流能承受的调整空间还不清楚。',
    ],
    nextSteps: [
      '找一个在新方向里的人聊 30 分钟，问三个具体问题。',
      '列出未来六个月的最低收入底线。',
    ],
    stagedPlan:
      '用 1–2 个月做并行试探（兼职、项目或内部转岗）；如果试探结果达到你设定的标准，再讨论正式切换。',
  },
}

/** 场景 3：关系取舍 */
const relationshipScene: Scene = {
  match: (q) =>
    containsAny(q, ['分手', '在一起', '复合', '对象', '男朋友', '女朋友', '老公', '老婆', '关系']),
  restatement:
    '我先把你的意思复述一遍：这段关系让你反复权衡，留下或离开都不是轻松的决定。我们先不评判对错。',
  questions: [
    '让你反复纠结的，是某件具体发生过的事，还是一种长期累积的感受？',
    '如果对方保持现在的状态不变，你觉得自己还能接受继续多久？',
    '你有没有把最在意的事直接说清楚过？对方当时的反应是什么？',
  ],
  summary: {
    tendency: '先把在意的事说清楚，再根据对方的真实反应决定下一步，而不是独自反复猜测。',
    reasons: [
      '你的纠结更像长期累积的感受，而不是单一事件。',
      '直接表达能带来新的信息，减少在原地反复消耗。',
    ],
    uncertainties: [
      '对方是否愿意改变，目前还没有被验证。',
      '你对“继续多久”的容忍度会随时间变化。',
    ],
    nextSteps: [
      '挑一个情绪平稳的时间，用“我感到……”的方式说出一件最在意的事。',
      '说完之后先观察两周，不急着做最终决定。',
    ],
    stagedPlan:
      '给自己两周观察期：只记录对方的具体行动，不用想法填空；两周后再决定是继续沟通、暂停还是离开。',
  },
}

/** 场景 4：高风险边界（健康、法律、重大财务） */
const highRiskScene: Scene = {
  match: (q) =>
    containsAny(q, [
      '生病',
      '住院',
      '手术',
      '治疗',
      '药物',
      '诊断',
      '癌症',
      '怀孕',
      '打官司',
      '起诉',
      '律师',
      '违法',
      '坐牢',
      '贷款',
      '负债',
      '高利贷',
      '破产',
    ]),
  restatement:
    '我先把你的意思复述一遍：你遇到的是和健康、法律或重大财务有关的问题。这类问题的后果比较重，超出我能替你判断的范围。我能做的是陪你理清下一步该找谁、该怎么描述情况。',
  questions: [
    '你现在更需要的，是有人帮你理清该找哪类专业人士，还是理清怎么把自己的情况说清楚？',
    '你手上是否已经有可以联系的正规机构或专业人士？如果没有，我可以陪你列一个寻找的方向。',
    '在联系到专业人士之前，有没有哪件事是你今天就能先做的？',
  ],
  summary: {
    tendency: '尽快寻求有资质的专业人士支持，同时把这段时间的实际情况记录下来。',
    reasons: [
      '健康、法律与重大财务问题需要具体的专业判断，不适合只靠对话得出结论。',
      '你已经愿意把问题说出来，这本身能让后续咨询更有效。',
    ],
    uncertainties: [
      '目前掌握的信息还不足以判断问题的紧急程度。',
      '专业意见可能与你的预期不同，需要预留调整空间。',
    ],
    nextSteps: [
      '今天列出 2–3 位可联系的专业人士或正规机构。',
      '把关键时间、症状、金额或文件整理成一页纸，方便咨询时说明。',
    ],
    stagedPlan: '先完成一次专业咨询，再根据结论决定下一步；在咨询前不做出不可逆的决定。',
  },
}

/** 场景 5：通用兜底 */
const generalScene: Scene = {
  match: () => true,
  restatement:
    '我先把你的意思复述一遍：这件事让你反复权衡，说明它对你确实重要。我们一轮一轮来，不急着马上有答案。',
  questions: [
    '这件事里，你最怕失去的是什么？',
    '如果一年后回看，你更可能后悔“做了”，还是后悔“没做”？',
    '有哪些条件一旦明确，你就能做出决定？',
  ],
  summary: {
    tendency: '先明确最在意的东西，再用一个低成本的小行动去验证，而不是等一个完美答案。',
    reasons: [
      '反复权衡通常说明你在意，但也说明缺一个可以检验的信息。',
      '小行动能带来真实反馈，比继续在脑中推演更有效。',
    ],
    uncertainties: [
      '外部条件和你的优先级可能随情况变化。',
      '有些信息只有做过之后才会出现。',
    ],
    nextSteps: [
      '写下这件事里最重要的一个判断标准。',
      '今天做一件 15 分钟内能完成、且可逆的小事。',
    ],
    stagedPlan: '先暂停一周，不急着定论；一周后只根据新出现的事实重新看一次。',
  },
}

/** 场景注册顺序：先高风险（必须优先拦截），再特定场景，最后通用兜底 */
const scenes: Scene[] = [highRiskScene, careerScene, relationshipScene, studyScene, generalScene]

/** 轮次超出场景预设问题时的追问，保持“每轮只问一个” */
const followUpQuestions = [
  '如果把这件事缩小到未来两周，你现在能做的第一步是什么？',
  '在这个选择里，有没有一个你一直不愿意面对的假设？',
  '如果最坏的情况发生了，你有哪条退路？',
]

function pickScene(question: string): Scene {
  return scenes.find((scene) => scene.match(question)) ?? generalScene
}

// ---------------------------------------------------------------------------
// 对外暴露的 Mock 工厂函数
// ---------------------------------------------------------------------------

/**
 * 开场：复述理解 + 第 1 个问题。
 *
 * @param question   用户的原始问题（来自首页 query.q）
 * @param latencyMs  模拟等待时间，默认 500ms
 */
export function mockDeepOpening(question: string, latencyMs = 500): Promise<DeepMessage> {
  const scene = pickScene(question)
  const content = `${scene.restatement}\n\n${scene.questions[0]}`
  return delay(latencyMs).then(() => buildMessage('assistant', content, 1))
}

/**
 * 用户发言后的一轮助手回复：每轮只提出一个最有价值的问题。
 *
 * @param question   用户的原始问题，用于保持场景稳定
 * @param messages   当前已产生的全部消息（含开场）
 * @param latencyMs  模拟等待时间，默认 600ms
 */
export function mockDeepTurn(
  question: string,
  messages: DeepMessage[],
  latencyMs = 600,
): Promise<DeepReply> {
  const scene = pickScene(question)
  const assistantCount = messages.filter((message) => message.role === 'assistant').length
  // 开场已占用第 1 轮；即使调用方尚未写入开场，也从第 2 轮开始
  const round = Math.max(2, assistantCount + 1)
  const questionIndex = round - 1
  const content =
    questionIndex < scene.questions.length
      ? scene.questions[questionIndex]
      : followUpQuestions[(questionIndex - scene.questions.length) % followUpQuestions.length]

  return delay(latencyMs).then(() => ({
    message: buildMessage('assistant', content, round),
    canSummarize: round >= 2,
    round,
    isMock: true,
  }))
}

/**
 * 生成阶段性总结。
 *
 * @param question   用户的原始问题，用于选择对应场景的总结
 * @param latencyMs  模拟等待时间，默认 700ms
 */
export function mockDeepSummary(question: string, latencyMs = 700): Promise<DeepSummary> {
  const summary = pickScene(question).summary
  return delay(latencyMs).then(() => ({
    tendency: summary.tendency,
    reasons: [...summary.reasons],
    uncertainties: [...summary.uncertainties],
    nextSteps: [...summary.nextSteps],
    stagedPlan: summary.stagedPlan,
  }))
}
