/**
 * 冲动拦截 API 映射纯函数：后端 snake_case → 前端 camelCase。
 *
 * 单独拆出无运行时依赖的映射模块，便于 Node 原生测试直接导入验证；
 * 业务请求仍在 decisions.ts 中组合 request 与该映射。
 */

import type {
  CoolingPeriod,
  CostStatus,
  ImpulseAlternative,
  ImpulseCostItem,
  ImpulseCostKey,
  ImpulseInterceptionResult,
  ImpulseMotive,
} from '../types/impulseInterception'

export interface ImpulseCostDto {
  key: ImpulseCostKey
  label: string
  status: CostStatus
  detail: string | null
  to_verify: string | null
}

export interface ImpulseMotiveDto {
  id: string
  statement: string
  basis: string
}

export interface ImpulseAlternativeDto {
  id: string
  title: string
  description: string
  validation_signal: string
}

export interface ImpulseCoolingDto {
  suggested_days: number
  rationale: string
  during_period: string[]
  revisit_conditions: string[]
}

export interface ImpulseInterceptionDto {
  mode: 'impulse'
  acknowledgement: string
  motive_summary: string
  motives: ImpulseMotiveDto[]
  motives_note: string
  costs: ImpulseCostDto[]
  unknowns: string[]
  alternatives: ImpulseAlternativeDto[]
  cooling_period: ImpulseCoolingDto
  needs_clarification: boolean
  clarifying_question: string | null
  risk_notice: string | null
  result_source: 'ai'
}

function toCost(dto: ImpulseCostDto): ImpulseCostItem {
  return {
    key: dto.key,
    label: dto.label,
    status: dto.status,
    detail: dto.detail,
    toVerify: dto.to_verify,
  }
}

function toMotive(dto: ImpulseMotiveDto): ImpulseMotive {
  return { id: dto.id, statement: dto.statement, basis: dto.basis }
}

function toAlternative(dto: ImpulseAlternativeDto): ImpulseAlternative {
  return {
    id: dto.id,
    title: dto.title,
    description: dto.description,
    validationSignal: dto.validation_signal,
  }
}

function toCooling(dto: ImpulseCoolingDto): CoolingPeriod {
  return {
    suggestedDays: dto.suggested_days,
    rationale: dto.rationale,
    duringPeriod: dto.during_period,
    revisitConditions: dto.revisit_conditions,
  }
}

/** 空风险提示转换为 undefined，便于页面按需展示；不补造任何分析内容 */
export function toImpulseInterceptionResult(
  dto: ImpulseInterceptionDto,
): ImpulseInterceptionResult {
  return {
    mode: dto.mode,
    acknowledgement: dto.acknowledgement,
    motiveSummary: dto.motive_summary,
    motives: dto.motives.map(toMotive),
    motivesNote: dto.motives_note,
    costs: dto.costs.map(toCost),
    unknowns: dto.unknowns,
    alternatives: dto.alternatives.map(toAlternative),
    coolingPeriod: toCooling(dto.cooling_period),
    needsClarification: dto.needs_clarification,
    clarifyingQuestion: dto.clarifying_question,
    riskNotice: dto.risk_notice || undefined,
    resultSource: dto.result_source,
  }
}
