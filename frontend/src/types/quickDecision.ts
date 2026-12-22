/**
 * 快速决定模式的前端类型定义。
 *
 * 后端接口字段（snake_case，见 TECH.md 第 7 节输出结构建议）
 *   mode                  ← 对应前端 mode
 *   main_direction        ← 对应前端 mainDirection
 *   reason                ← 对应前端 reason
 *   next_step             ← 对应前端 nextStep
 *   risk_notice           ← 对应前端 riskNotice
 *   needs_clarification   ← 对应前端 needsClarification
 *   clarifying_question   ← 对应前端 clarifyingQuestion
 *
 * 真实 API 接入后，在 API 层把后端 snake_case 转换为前端 camelCase。
 */

export type QuickDecisionMode = 'quick'

export interface QuickDecisionResult {
  /** 模式标识，固定 'quick'，便于后续扩展 */
  mode: QuickDecisionMode
  /** 主要倾向：有条件的一句话，不是简单是/否 */
  mainDirection: string
  /** 简短理由：一两段话，温柔但清醒 */
  reason: string
  /** 下一步建议：一条可执行的小事 */
  nextStep: string
  /** 风险提示：可选；有风险才出现，温和不说教 */
  riskNotice?: string
  /** 是否需要先澄清才能给出结果 */
  needsClarification: boolean
  /** 需要澄清时问用户什么 */
  clarifyingQuestion?: string
  /** 结果来源：真实 AI 结果固定为 'ai'；旧 Mock 工厂不再设置该字段 */
  resultSource?: 'ai'
  /** 兼容旧 Mock 工厂；真实 AI 结果不再设置该字段 */
  isMock?: boolean
}

// ---------------------------------------------------------------------------
// 随机决定结果（快速决定改造，独立于上面的旧结果结构，旧结构保持不变）
// ---------------------------------------------------------------------------

/** 随机决定的方向：yes 表示做，no 表示不做 */
export type QuickOutcomeKind = 'yes' | 'no'

/** 动作类别：用于生成与问题匹配的自然表达，以及后续选择理由模板 */
export type QuickOutcomeCategory = 'go' | 'buy' | 'eat' | 'signup' | 'do' | 'choice' | 'yesno'

export interface QuickOutcome {
  /** 随机产生的方向，由前端决定，AI 不参与 */
  kind: QuickOutcomeKind
  /** 与问题自然对应的结果短语，如「去健身房」「今天先不去健身房」 */
  text: string
  /** 识别出的动作类别；无法可靠识别时为 yesno */
  category: QuickOutcomeCategory
  /** 正向动作短语（如「去健身房」），兜底类别为 null */
  action: string | null
}
