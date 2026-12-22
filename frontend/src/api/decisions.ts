/**
 * Decision 接口适配：把后端 snake_case 响应转换为前端类型。
 * 业务组件只依赖 camelCase 字段，不直接使用后端命名。
 */

import { request } from './http'
import { toImpulseInterceptionResult, type ImpulseInterceptionDto } from './impulseReview'
import { toQuickDecisionResult, type QuickDecisionDto } from './quickDecision'
import type { ImpulseInterceptionResult } from '../types/impulseInterception'
import type { QuickDecisionResult } from '../types/quickDecision'

interface DecisionResultDto {
  tendency: string
  reasons: string[]
  uncertainties: string[]
  next_steps: string[]
  staged_plan: string | null
}

interface DecisionDto {
  id: string
  mode: string
  question: string
  result: DecisionResultDto
  result_source: string
  created_at: string
  expires_at: string
}

export interface DecisionResult {
  tendency: string
  reasons: string[]
  uncertainties: string[]
  nextSteps: string[]
  stagedPlan: string | null
}

export interface CreateDecisionInput {
  mode: 'deep'
  question: string
  result: DecisionResult
}

export interface DecisionRecord {
  id: string
  mode: string
  question: string
  result: DecisionResult
  resultSource: string
  createdAt: string
}

function toDecisionRecord(dto: DecisionDto): DecisionRecord {
  return {
    id: dto.id,
    mode: dto.mode,
    question: dto.question,
    result: {
      tendency: dto.result.tendency,
      reasons: dto.result.reasons,
      uncertainties: dto.result.uncertainties,
      nextSteps: dto.result.next_steps,
      stagedPlan: dto.result.staged_plan,
    },
    resultSource: dto.result_source,
    createdAt: dto.created_at,
  }
}

/** 请求一次快速决定；失败时由统一 request 错误处理抛出，不回退本地随机答案 */
export async function fetchQuickDecision(
  question: string,
  supplement?: string,
): Promise<QuickDecisionResult> {
  const body: { question: string; supplement?: string } = { question }
  if (supplement) body.supplement = supplement
  const { data } = await request<QuickDecisionDto>('/decisions/quick', {
    method: 'POST',
    body,
  })
  return toQuickDecisionResult(data)
}

/** 请求一次冲动拦截分析；失败时由统一 request 错误处理抛出，不回退 Mock */
export async function fetchImpulseReview(
  question: string,
  supplement?: string,
): Promise<ImpulseInterceptionResult> {
  const body: { question: string; supplement?: string } = { question }
  if (supplement) body.supplement = supplement
  const { data } = await request<ImpulseInterceptionDto>('/decisions/impulse-review', {
    method: 'POST',
    body,
  })
  return toImpulseInterceptionResult(data)
}

/** 读取当前会话的历史决定；后端已按最新在前排序 */
export async function fetchDecisions(): Promise<DecisionRecord[]> {
  const { data } = await request<{ items: DecisionDto[] }>('/decisions')
  return data.items.map(toDecisionRecord)
}

/** 删除一条历史决定；失败时由统一 request 错误处理抛出 */
export async function deleteDecision(id: string): Promise<void> {
  await request<{ id: string }>(`/decisions/${id}`, { method: 'DELETE' })
}

/** ISO 时间 → 「11 月 30 日」；无法解析时原样返回 */
export function formatDecisionDate(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

/** 保存一次深度抉择的决定；同一内容重试沿用同一个幂等键 */
export async function createDecision(
  input: CreateDecisionInput,
  idempotencyKey: string,
): Promise<DecisionRecord> {
  const { data } = await request<DecisionDto>('/decisions', {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body: {
      mode: input.mode,
      question: input.question,
      result: {
        tendency: input.result.tendency,
        reasons: input.result.reasons,
        uncertainties: input.result.uncertainties,
        next_steps: input.result.nextSteps,
        staged_plan: input.result.stagedPlan,
      },
    },
  })
  return toDecisionRecord(data)
}
