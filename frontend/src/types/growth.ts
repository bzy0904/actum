/**
 * 「我的成长」能力卡片与历史决定的前端类型定义。
 *
 * 说明：
 * PRD 4.6 已列明能力卡片建议字段（能力名称、来源项目、完成时间、具体成果、
 * 用户自评或复盘、可选作品/证明链接），但 TECH.md 目前只列出 GrowthCard
 * 实体、尚未锁定字段命名（阶段 3 数据设计前不建表）。因此这里定义的是前端
 * Mock 阶段的内部契约，接入真实接口时在 API 适配层统一做字段转换。
 *
 * 约束（PRD 4.6）：
 * - 能力卡片不是权威认证，只有真实任务或成果记录可作为来源；
 * - 卡片内容基于用户自评或复盘，不由模型单方面断言。
 */

/** 一张能力卡片 */
export interface GrowthCard {
  id: string
  /** 能力名称 */
  name: string
  /** 来源项目：那件真实完成的行动或成果 */
  sourceProject: string
  /** 完成时间，固定展示字符串，如“11 月 30 日” */
  completedAt: string
  /** 具体成果：做到了什么，尽量写可验证的事实 */
  achievement: string
  /** 用户自评或简短复盘 */
  reflection: string
  /** 可选的作品/证明链接；没有时为 null */
  proofLink: string | null
  /** 演示数据标识 */
  isMock: true
}

/**
 * 真实接口返回的成长能力卡片（GET / POST /api/v1/growth-cards）。
 * 与演示类型分开：completedAt 保留后端 ISO 字符串，由页面负责格式化展示。
 */
export interface GrowthCardRecord {
  id: string
  /** 来源行动 id；一条行动最多对应一张卡片 */
  sourceTodoId: string
  /** 能力名称 */
  name: string
  /** 来源项目：完成行动时的标题快照 */
  sourceProject: string
  /** 完成时间（ISO 字符串），展示时使用 formatCompletedDate */
  completedAt: string
  /** 具体成果 */
  achievement: string
  /** 复盘与收获 */
  reflection: string
  /** 可选的作品/证明链接；本轮没有录入入口 */
  proofLink: string | null
}

/** 成果沉淀 / 编辑能力卡片弹窗提交的表单值（不含来源行动，由调用方补全） */
export interface GrowthCardFormValue {
  name: string
  achievement: string
  reflection: string
  /** 仅编辑模式提交；创建流程不包含该字段 */
  proofLink?: string | null
}

/** 能力卡片弹窗模式：创建（完成行动时沉淀）或编辑（我的成长） */
export type GrowthCardFormMode = 'create' | 'edit'

/** 一条历史决定记录 */
export interface HistoryDecision {
  id: string
  /** 当时面对的问题 */
  question: string
  /** 最终的决定 */
  conclusion: string
  /** 决定时间，固定展示字符串 */
  decidedAt: string
  /** 后来的进展或结果；尚未有结果时为 null */
  outcome: string | null
  /** 与该决定相关的能力卡片 id；无关联时为 null */
  relatedCardId: string | null
  /** 演示数据标识 */
  isMock: true
}
