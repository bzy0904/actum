/**
 * 冲动拦截模式的前端类型定义。
 *
 * 说明：
 * TECH.md 目前只明确了未来接口路径 `POST /api/v1/decisions/impulse-review`，
 * 尚未锁定该模式的响应字段，因此这里定义的是前端 Mock 阶段的内部契约。
 * 接入真实接口时在 API 适配层统一做字段转换，业务组件不直接依赖后端命名。
 */

export type ImpulseMode = 'impulse'

/** 成本维度：只在与当前场景相关时才出现，不强行凑满五项 */
export type ImpulseCostKey =
  | 'time'
  | 'economic'
  | 'opportunity'
  | 'reversibility'
  | 'failure'

/** known 表示用户已说明；unknown 表示尚未明确，不编造数值 */
export type CostStatus = 'known' | 'unknown'

export interface ImpulseCostItem {
  key: ImpulseCostKey
  label: string
  status: CostStatus
  /** 已明确时的说明；status 为 unknown 时为 null */
  detail: string | null
  /** 信息缺失时建议核对的内容；status 为 known 时为 null */
  toVerify: string | null
}

/** 可能的动机：非判断性推测，允许用户不认同 */
export interface ImpulseMotive {
  id: string
  /** 可能的动机，用“可能”“也许”等非断言表达 */
  statement: string
  /** 推测依据：来自用户描述的哪一部分 */
  basis: string
}

/** 替代方案：低成本、可逆的验证路径 */
export interface ImpulseAlternative {
  id: string
  title: string
  description: string
  /** 用这个方案验证什么信号，再决定是否执行原计划 */
  validationSignal: string
}

/** 冷静期建议：仅展示建议，不做真实倒计时、通知或后台计时 */
export interface CoolingPeriod {
  suggestedDays: number
  /** 时长依据：来自场景的成本、可逆性与紧迫程度 */
  rationale: string
  duringPeriod: string[]
  revisitConditions: string[]
}

export interface ImpulseInterceptionResult {
  mode: ImpulseMode
  /** 先接住冲动：复述用户想做的事，不立即否定 */
  acknowledgement: string
  motiveSummary: string
  /** 可能的动机，允许用户不认同 */
  motives: ImpulseMotive[]
  /** 固定提示：动机只是推测，不认同可以跳过 */
  motivesNote: string
  /** 只包含与当前场景相关的成本维度，缺失信息标为 unknown */
  costs: ImpulseCostItem[]
  /** 用户描述中未明确、但会影响判断的信息 */
  unknowns: string[]
  alternatives: ImpulseAlternative[]
  coolingPeriod: CoolingPeriod
  needsClarification: boolean
  clarifyingQuestion: string | null
  /** 风险提示：由 AI 按语义判断，没有时不展示 */
  riskNotice?: string
  /** 结果来源：真实 AI 结果固定为 'ai' */
  resultSource?: 'ai'
  /** 兼容旧 Mock 工厂；真实 AI 结果不再设置该字段 */
  isMock?: boolean
}
