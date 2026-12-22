/**
 * 深度思考页面的 localStorage 草稿存取。
 *
 * 设计原则：
 * - 草稿按用户 ID 隔离；未登录时使用独立的匿名命名空间；
 * - 草稿只写 localStorage，从不写 decisions 表；
 * - decisions 只在用户主动点「保存这次决定」时写一次；
 * - 保存决定**不清**草稿，只把 saved: true 写进草稿；
 * - 草稿在用户显式「新建对话」或「开始新对话」时清除。
 */

import type { DeepMessage, DeepSummary } from '../types/deepTalk'

const STORAGE_KEY_PREFIX = 'shinian.deep.draft.v1'

/** 登录用户使用不可变的用户 ID；null 表示未登录。旧的无归属 key 不再读取。 */
function storageKey(ownerId: string | null): string {
  return ownerId === null
    ? `${STORAGE_KEY_PREFIX}:anonymous`
    : `${STORAGE_KEY_PREFIX}:user:${encodeURIComponent(ownerId)}`
}

export interface DeepDraft {
  question: string
  messages: DeepMessage[]
  canSummarize: boolean
  summary: DeepSummary | null
  saved: boolean
  /** 输入框里还没发送的文字 */
  draftInput: string
  /** 上次写入的毫秒时间戳 */
  updatedAt: number
}

/** 一条消息是否结构完整 */
function isValidMessage(value: unknown): value is DeepMessage {
  if (typeof value !== 'object' || value === null) return false
  const obj = value as Record<string, unknown>
  return (
    typeof obj.id === 'string' &&
    (obj.role === 'user' || obj.role === 'assistant') &&
    typeof obj.content === 'string' &&
    typeof obj.round === 'number'
  )
}

/** 总结结构是否完整 */
function isValidSummary(value: unknown): value is DeepSummary {
  if (typeof value !== 'object' || value === null) return false
  const obj = value as Record<string, unknown>
  const isStrArr = (v: unknown) =>
    Array.isArray(v) && v.every((item) => typeof item === 'string')
  return (
    typeof obj.tendency === 'string' &&
    isStrArr(obj.reasons) &&
    isStrArr(obj.uncertainties) &&
    isStrArr(obj.nextSteps) &&
    (obj.stagedPlan === null || typeof obj.stagedPlan === 'string')
  )
}

/** 草稿整体结构校验；不合法则返回 null（当作没有草稿处理） */
function isValidDraft(value: unknown): value is DeepDraft {
  if (typeof value !== 'object' || value === null) return false
  const obj = value as Record<string, unknown>
  if (typeof obj.question !== 'string') return false
  if (!Array.isArray(obj.messages) || !obj.messages.every(isValidMessage)) return false
  if (typeof obj.canSummarize !== 'boolean') return false
  if (obj.summary !== null && obj.summary !== undefined && !isValidSummary(obj.summary))
    return false
  if (typeof obj.saved !== 'boolean') return false
  if (typeof obj.draftInput !== 'string') return false
  if (typeof obj.updatedAt !== 'number') return false
  return true
}

export function saveDraft(draft: DeepDraft, ownerId: string | null = null): void {
  try {
    localStorage.setItem(storageKey(ownerId), JSON.stringify(draft))
  } catch {
    // quota 或隐私模式下静默失败——草稿丢了体验不好，但也不能让页面崩
  }
}

export function loadDraft(ownerId: string | null = null): DeepDraft | null {
  try {
    const raw = localStorage.getItem(storageKey(ownerId))
    if (!raw) return null
    const parsed = JSON.parse(raw) as unknown
    return isValidDraft(parsed) ? parsed : null
  } catch {
    return null
  }
}

export function clearDraft(ownerId: string | null = null): void {
  try {
    localStorage.removeItem(storageKey(ownerId))
  } catch {
    // ignore
  }
}

export function hasDraft(ownerId: string | null = null): boolean {
  return loadDraft(ownerId) !== null
}

/** 草稿是否对应当前归属下的某个问题（两边 trim 后精确比较） */
export function isDraftFor(question: string, ownerId: string | null = null): boolean {
  const draft = loadDraft(ownerId)
  if (!draft) return false
  return draft.question.trim() === question.trim()
}
