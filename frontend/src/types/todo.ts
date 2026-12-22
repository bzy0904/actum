/**
 * 「我的行动」待办相关的前端类型定义。
 *
 * 说明：
 * PRD 4.5 已明确待办字段方向（标题、目标说明、下一步动作、可选截止日期、
 * 阶段目标、状态、完成记录），但 TECH.md 目前只列出 Todo / TodoProgress
 * 实体，尚未锁定字段命名。因此这里定义的是前端 Mock 阶段的内部契约，
 * 接入真实接口时在 API 适配层统一做字段转换，业务组件不直接依赖后端命名。
 */

/** 待办的五种状态 */
export type TodoStatus = 'todo' | 'doing' | 'done' | 'paused' | 'dropped'

/** 阶段目标：MVP 阶段只记录一个可量化的推进进度 */
export interface TodoStageGoal {
  /** 阶段名称，如“申请材料” */
  label: string
  /** 已完成数量，不超过 total */
  completed: number
  /** 总数量 */
  total: number
}

/** 一条进展记录 */
export interface TodoProgressEntry {
  id: string
  /** 固定展示日期，如“11 月 18 日”；不依赖当前时间 */
  date: string
  /** 这一步实际做了什么 */
  summary: string
  /** 遇到的阻碍；没有时为空 */
  obstacle: string | null
  /** 下一步建议；没有时为空 */
  nextStep: string | null
}

export interface TodoItem {
  id: string
  title: string
  /** 这个待办想达成的目标 */
  goal: string
  /** 接下来最小的一步行动 */
  nextAction: string
  /** 截止日期展示字符串；没有截止日期时为 null */
  dueDate: string | null
  /** 后端原始 YYYY-MM-DD，用于编辑表单的 date input；Mock 数据可缺省 */
  dueDateRaw?: string | null
  status: TodoStatus
  /** 阶段目标；没有拆阶段时为 null */
  stageGoal: TodoStageGoal | null
  /** 进展记录；待开始任务为空数组，不虚构已发生的事 */
  progress: TodoProgressEntry[]
  /**
   * 状态说明：
   * - 已完成：简短复盘
   * - 已暂停：暂停原因
   * - 已放弃：放弃原因（中性表达，不描述为失败）
   * - 其他状态：null
   */
  statusNote: string | null
  /** 完成时间（ISO 字符串）；未完成或历史数据缺失时为 null */
  completedAt: string | null
  /**
   * 后端乐观锁版本号：接入真实接口后由服务端返回。
   * Mock 数据不参与 PATCH，因此允许缺省。
   */
  version?: number
  /** 是否演示数据；真实接口返回 false */
  isMock: boolean
}
