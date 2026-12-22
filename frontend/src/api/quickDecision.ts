/**
 * 快速决定 API 映射纯函数：后端 snake_case → 前端 camelCase。
 *
 * 单独拆出无运行时依赖的映射模块，便于 Node 原生测试直接导入验证；
 * 业务请求仍在 decisions.ts 中组合 request 与该映射。
 */

import type { QuickDecisionResult } from '../types/quickDecision'

export interface QuickDecisionDto {
  mode: 'quick'
  main_direction: string
  reason: string
  next_step: string
  risk_notice: string
  needs_clarification: boolean
  clarifying_question: string
  result_source: 'ai'
}

/** 空风险提示转换为 undefined，便于页面按需展示；不补造任何答案内容 */
export function toQuickDecisionResult(dto: QuickDecisionDto): QuickDecisionResult {
  return {
    mode: dto.mode,
    mainDirection: dto.main_direction,
    reason: dto.reason,
    nextStep: dto.next_step,
    riskNotice: dto.risk_notice || undefined,
    needsClarification: dto.needs_clarification,
    clarifyingQuestion: dto.clarifying_question || undefined,
    resultSource: dto.result_source,
  }
}
