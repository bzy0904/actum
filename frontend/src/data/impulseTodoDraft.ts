/**
 * 把冲动拦截结论的四种确认动作转换为待办参数。
 *
 * 纯函数：不读写 DOM、不发请求、不修改入参，便于直接单元测试。
 * 只有在用户确认后才调用；本模块不判断是否应该创建待办。
 */

import type { ImpulseInterceptionResult } from '../types/impulseInterception'

/** adopt：采纳替代方案；modify：修改方案；cooling：设置冷静期；proceed：仍决定执行 */
export type ImpulseTodoAction = 'adopt' | 'modify' | 'cooling' | 'proceed'

export interface ImpulseTodoDraft {
  title: string
  goal: string
  nextAction: string
  /** YYYY-MM-DD；null 表示不设到期日 */
  dueDate: string | null
  sourceType: 'impulse'
}

export interface ImpulseTodoDraftInput {
  action: ImpulseTodoAction
  result: ImpulseInterceptionResult
  /** 用户的原始问题，作为待办目标与标题来源 */
  question: string
  /** 便于测试注入「今天」；默认当前本地时间 */
  today?: Date
  /** 采纳或修改时选择的替代方案下标；默认第一个 */
  alternativeIndex?: number
  /** 修改方案时用户的编辑内容 */
  edits?: { title?: string; nextAction?: string }
}

/** 与后端 TodoCreate 的字段限制保持一致 */
const TITLE_MAX = 80
const GOAL_MAX = 500
const NEXT_ACTION_MAX = 200

const COOLING_PREFIX = '冷静期：'
const COOLING_FALLBACK_ACTION = '冷静期内先不执行这件事，到期后重新评估'
const PROCEED_FALLBACK_ACTION = '按原计划执行，并记录实际结果'

/** 合并换行与连续空白，避免把用户的多行描述原样写进标题 */
function normalizeText(value: string): string {
  return value.replace(/\s+/g, ' ').trim()
}

function truncate(value: string, max: number): string {
  const text = normalizeText(value)
  if (text.length <= max) return text
  return `${text.slice(0, max - 1)}…`
}

function formatDate(date: Date): string {
  const year = date.getFullYear()
  const month = `${date.getMonth() + 1}`.padStart(2, '0')
  const day = `${date.getDate()}`.padStart(2, '0')
  return `${year}-${month}-${day}`
}

function addDays(date: Date, days: number): Date {
  const next = new Date(date.getTime())
  next.setDate(next.getDate() + days)
  return next
}

function buildDraft(
  question: string,
  title: string,
  nextAction: string,
  dueDate: string | null,
): ImpulseTodoDraft {
  return {
    title: truncate(title, TITLE_MAX),
    goal: truncate(question, GOAL_MAX),
    nextAction: truncate(nextAction, NEXT_ACTION_MAX),
    dueDate,
    sourceType: 'impulse',
  }
}

export function buildImpulseTodoDraft(input: ImpulseTodoDraftInput): ImpulseTodoDraft {
  const question = normalizeText(input.question)

  if (input.action === 'adopt') {
    const alternative = input.result.alternatives[input.alternativeIndex ?? 0]
    if (!alternative) throw new Error('没有可采纳的替代方案')
    return buildDraft(question, alternative.title, alternative.description, null)
  }

  if (input.action === 'modify') {
    const title = normalizeText(input.edits?.title ?? '')
    if (!title) throw new Error('请先填写修改后的方案标题')
    const alternative = input.result.alternatives[input.alternativeIndex ?? 0]
    const nextAction =
      normalizeText(input.edits?.nextAction ?? '') || alternative?.description || ''
    if (!nextAction) throw new Error('请先填写下一步要做什么')
    return buildDraft(question, title, nextAction, null)
  }

  if (input.action === 'cooling') {
    const days = Math.max(1, Math.round(input.result.coolingPeriod.suggestedDays))
    const firstDuring =
      input.result.coolingPeriod.duringPeriod.map(normalizeText).find(Boolean) ??
      COOLING_FALLBACK_ACTION
    return buildDraft(
      question,
      `${COOLING_PREFIX}${question}`,
      firstDuring,
      formatDate(addDays(input.today ?? new Date(), days)),
    )
  }

  // proceed：仍决定执行时创建原计划待办，不附加劝阻文案
  return buildDraft(question, question, PROCEED_FALLBACK_ACTION, null)
}

/** 转换为 POST /todos 的请求体；source_type 固定为 impulse */
export function toCreateTodoBody(draft: ImpulseTodoDraft): {
  title: string
  goal: string
  next_action: string
  due_date: string | null
  source_type: string
} {
  return {
    title: draft.title,
    goal: draft.goal,
    next_action: draft.nextAction,
    due_date: draft.dueDate,
    source_type: draft.sourceType,
  }
}
