/**
 * 深度抉择模式的前端类型定义。
 *
 * 说明：
 * TECH.md 已规划未来接口 `POST /api/v1/conversations` 与
 * `POST /api/v1/conversations/{id}/messages`，但尚未锁定响应字段。
 * 因此这里定义的是前端 Mock 阶段的内部契约，接入真实接口时
 * 在 API 适配层统一做字段转换，业务组件不直接依赖后端命名。
 */

export type DeepRole = 'user' | 'assistant'

/** 一条对话消息 */
export interface DeepMessage {
  id: string
  role: DeepRole
  content: string
  /** 助手消息的轮次；用户消息沿用其回复的轮次 */
  round: number
}

/**
 * 阶段性总结：对应 PRD 4.4 第 5 步。
 * 包含倾向、理由、不确定性、下一步行动，以及可选的阶段性方案。
 */
export interface DeepSummary {
  tendency: string
  reasons: string[]
  uncertainties: string[]
  nextSteps: string[]
  /** 允许“先暂停一段时间，再按条件决定”；没有时为空 */
  stagedPlan: string | null
}

/** 一轮助手回复 */
export interface DeepReply {
  message: DeepMessage
  /** 本轮之后是否已积累足够信息，可以生成阶段性总结 */
  canSummarize: boolean
  round: number
  isMock: true
}
