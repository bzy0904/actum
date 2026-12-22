/**
 * 快速决定模式的 Mock 数据工厂。
 *
 * 设计原则：
 * 1. 倾向是有条件的，不说"是"或"否"，而是"如果…建议…；如果…可以…"
 * 2. 覆盖多个典型场景，每个场景都给出 倾向 + 理由 + 下一步 + 风险提示
 * 3. 澄清分支接收补充信息，第二次生成的结果会体现补充内容
 * 4. 全部为演示数据，isMock 固定 true
 *
 * 接入真实 AI 时，本文件可整体替换为 API 调用 + snake_case → camelCase 转换；
 * 业务组件不受影响。
 */

import type { QuickDecisionResult } from '../../types/quickDecision'

interface Scene {
  /** 场景匹配函数：根据原始问题和补充信息命中 */
  match: (question: string, supplement?: string) => boolean
  /** 命中后是否走澄清分支 */
  needsClarification: boolean
  /** 原始问题下的结果生成函数（需要澄清时也返回澄清提问） */
  resolve: (question: string, supplement?: string) => QuickDecisionResult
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

// ---------------------------------------------------------------------------
// 典型场景定义
// ---------------------------------------------------------------------------

/** 场景 1：学习 / 考试类（考研、考证、升学、比赛） */
const studyExamScene: Scene = {
  match: (q, s) =>
    containsAny(q, ['考研', '考公', '考证', '考试', '比赛', '留学', '读研', '升学', '跨专业']) ||
    Boolean(s && containsAny(s, ['考研', '考公', '考证', '考试', '比赛'])),
  needsClarification: false,
  resolve: (_question) => ({
    mode: 'quick',
    mainDirection:
      '如果这件事在半年内是你的核心优先级，建议专注去准备；如果只是"试试也好"，可以先做一轮自测再决定。',
    reason:
      '考试类决定的关键不是"要不要"，而是"你愿意为它投入多少时间窗口"。很多人焦虑来自目标模糊——既想要结果，又不想压缩日常的节奏。',
    nextStep: '今晚花 30 分钟列一张清单：如果去准备，每周能固定投入的小时数是多少？',
    riskNotice:
      '如果同时在考虑两到三件大事，建议先只抓一件。分散精力往往比选错方向更消耗。',
    needsClarification: false,
    isMock: true,
  }),
}

/** 场景 2：工作 / 职业切换（跳槽、辞职、转行） */
const careerSwitchScene: Scene = {
  match: (q, s) =>
    containsAny(q, ['跳槽', '辞职', '转行', '换工作', '换行业', 'offer', '新工作']) ||
    Boolean(s && containsAny(s, ['跳槽', '辞职', '转行', '换工作'])),
  needsClarification: false,
  resolve: () => ({
    mode: 'quick',
    mainDirection:
      '如果新机会在收入之外还能满足你最近明确的三个需求中的至少两个，可以认真考虑；否则建议先稳住现有节奏，用业余时间试探。',
    reason:
      '职业切换的压力往往来自收入波动和不确定性。但比起"跳还是不跳"，更重要的是你能否说出"我要什么"——不要因为不喜欢现在就盲目跳去下一个。',
    nextStep: '列一张纸：现在这份工作最让你消耗的三件事 + 最让你满意的三件事，看看新旧机会的对比。',
    riskNotice:
      '裸辞有风险。如果手头没有至少六个月的生活费缓冲，建议先拿到下一个明确的 offer 再动。',
    needsClarification: false,
    isMock: true,
  }),
}

/** 场景 3：关系类（在一起、分手、要不要继续） */
const relationshipScene: Scene = {
  match: (q, s) =>
    containsAny(q, ['分手', '在一起', '复合', '对象', '男朋友', '女朋友', '老公', '老婆', '关系']) ||
    Boolean(s && containsAny(s, ['分手', '在一起', '复合', '对象'])),
  needsClarification: false,
  resolve: () => ({
    mode: 'quick',
    mainDirection:
      '如果在冷静一天之后，你仍然觉得"不想再这样继续"，那就把你的感受坦诚地说出来；如果只是当下情绪上头，先等一周再谈。',
    reason:
      '关系中的决定最容易被短期情绪放大。愤怒、委屈、委屈感消退后的平静，才是判断要不要继续的真实底色。',
    nextStep: '今晚写一封只给自己看的信：你最在意对方的哪三件事？有没有最近已经不再重要的？',
    riskNotice:
      '冲动时说的狠话，冷静后往往会后悔。重要的话建议写下来，等第二天再决定要不要说出口。',
    needsClarification: false,
    isMock: true,
  }),
}

/** 场景 4：高风险边界（健康、法律、重大财务）—— 必须先声明能力边界 */
const highRiskScene: Scene = {
  match: (q) =>
    containsAny(q, ['生病', '住院', '治疗', '药物', '手术']) ||
    containsAny(q, ['打官司', '起诉', '律师', '违法']) ||
    containsAny(q, ['借钱', '贷款', '高利贷', '负债', '创业']),
  needsClarification: false,
  resolve: () => ({
    mode: 'quick',
    mainDirection: '这类问题我不适合代替你做决定，建议你尽快找专业人士聊一聊。',
    reason:
      '健康、法律、大额财务都属于超出"快速建议"边界的领域，它们的后果重、信息门槛高，最需要的是有资质的人给你具体判断。',
    nextStep:
      '先列一个你能联系到的专业人士名单（医生 / 律师 / 靠谱的财务顾问），今天之内发一条消息预约咨询。',
    riskNotice:
      '不要在网上找答案替代专业意见。专业咨询可能花几百块，但能帮你避免几万块或更糟的后果。',
    needsClarification: false,
    isMock: true,
  }),
}

/**
 * 场景 5：澄清分支 —— 用户的问题太模糊，无法给有价值的倾向
 * 条件：问题太短（≤ 6 字），或命中"要不要"但缺少具体对象和背景
 *
 * 首次调用（supplement 为空）：返回澄清提问
 * 二次调用（supplement 有内容）：把原始问题 + 补充信息拼起来，再交给 scenes 重新匹配
 *   —— 这样用户补充完后，能命中真实场景并看到有条件的倾向
 */
const clarificationScene: Scene = {
  match: (q) => {
    const trimmed = q.trim()
    if (trimmed.length <= 6) return true
    // "要不要 X"但 X 很短，比如"要不要做"、"要不要去"
    if (/要不要.{0,8}$/.test(trimmed) && trimmed.length <= 14) return true
    return false
  },
  needsClarification: true,
  resolve: (question, supplement) => {
    // 有补充信息：把原始问题 + 补充文本拼起来，走完整场景匹配
    if (supplement && supplement.trim().length > 0) {
      const merged = `${question}（补充：${supplement.trim()}）`
      const nextScene = scenesWithoutClarification.find((s) => s.match(merged, supplement))
      if (nextScene) {
        // 命中真实场景，正常返回结果
        return {
          ...nextScene.resolve(merged, supplement),
          // 确保 needsClarification 一定为 false（二次澄清会让体验陷入循环）
          needsClarification: false,
        }
      }
      // 仍然没命中：兜底给一个通用结果，但这次不再澄清
      return {
        mode: 'quick',
        mainDirection:
          `结合你补充的信息来看，如果这件事后果不轻，建议先列清楚最坏情况再走；如果只是小事，可以先按你目前倾向试一下。`,
        reason:
          `你说"${supplement.trim()}"，我能感受到你在这件事上的真实处境。很多时候，把模糊的犹豫具体化之后，方向反而就出来了。`,
        nextStep:
          `今晚花 15 分钟，写一条关于"${question}"的具体小行动——不需要完美，能执行就行。`,
        riskNotice:
          '如果这件事会牵连到其他人，动之前最好先跟他们打个招呼。',
        needsClarification: false,
        isMock: true,
      }
    }
    // 无补充信息：返回澄清提问
    return {
      mode: 'quick',
      mainDirection: '',
      reason: '',
      nextStep: '',
      riskNotice: undefined,
      clarifyingQuestion: `关于"${question}"，能再多说一点吗？比如这件事的具体情况、你现在的处境、以及纠结的点在哪里？`,
      needsClarification: true,
      isMock: true,
    }
  },
}

// ---------------------------------------------------------------------------
// 通用兜底场景（未命中任何特定场景时走这里）
// ---------------------------------------------------------------------------

const fallbackScene: Scene = {
  match: () => true,
  needsClarification: false,
  resolve: (question) => ({
    mode: 'quick',
    mainDirection:
      '如果这件事对你来说不是"错了就彻底没回头"的类型，可以先按你目前倾向的方向小步试一下；如果后果很重，建议先列清楚最坏情况再走。',
    reason:
      '不是所有决定都要一次选对方向。很多时候，犹豫反而让我们错过了本来可以积累的经验。给自己留一条退路，然后往前走一小步。',
    nextStep: `今天之内，找一件跟"${question}"相关的、15 分钟以内能完成的小事，先动起来看看感受。`,
    riskNotice:
      '如果这件事会影响他人或有不可逆的代价，动之前最好先跟相关的人打个招呼。',
    needsClarification: false,
    isMock: true,
  }),
}

/** 不包含澄清场景的列表，供 clarificationScene 补充后二次匹配使用。
 * 声明在 fallbackScene 之后，避免"先使用后声明"的类型检查错误。 */
const scenesWithoutClarification: Scene[] = [
  highRiskScene,
  careerSwitchScene,
  relationshipScene,
  studyExamScene,
  fallbackScene,
]

// 场景注册顺序：先高风险（必须优先拦截），再特定场景，再澄清，再兜底
const scenes: Scene[] = [
  highRiskScene,
  careerSwitchScene,
  relationshipScene,
  studyExamScene,
  clarificationScene, // 澄清兜底放特定场景之后、通用兜底之前
  fallbackScene,
]

// ---------------------------------------------------------------------------
// 对外暴露的工厂函数
// ---------------------------------------------------------------------------

/**
 * 根据用户问题生成 Mock 快速决定结果。
 *
 * @param question  用户的原始问题（来自首页 query.q）
 * @param supplement 用户的补充回答（澄清提问后；首次调用传空字符串即可）
 * @param latencyMs  模拟等待时间，默认 500ms
 * @returns Promise<QuickDecisionResult> —— 带延迟的结果，组件可用 async/await 模拟异步
 */
export function mockQuickDecision(
  question: string,
  supplement = '',
  latencyMs = 500,
): Promise<QuickDecisionResult> {
  return new Promise((resolve) => {
    setTimeout(() => {
      const scene = scenes.find((s) => s.match(question, supplement))
      resolve(scene!.resolve(question, supplement))
    }, latencyMs)
  })
}
