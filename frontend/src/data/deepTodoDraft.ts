/**
 * 把 Deep 阶段性总结里的一条「下一步」转换为待办参数。
 *
 * 纯函数：不读写 DOM、不发请求、不修改入参，便于直接单元测试。
 * 只有在用户确认后才调用；本模块不判断是否应该创建待办。
 */

import type { CreateTodoInput } from '../api/todos'

export interface DeepTodoDraftInput {
  /** 用户的原始问题，作为待办目标 */
  question: string
  /** 用户从总结里选中的一条下一步 */
  nextStep: string
  /** 用户在面板里改写的标题与下一步；留空时回退到选中的下一步 */
  edits?: { title?: string; nextAction?: string }
}

/** 与后端 TodoCreate 的字段限制保持一致 */
const TITLE_MAX = 80
const GOAL_MAX = 500
const NEXT_ACTION_MAX = 200

/** 合并换行与连续空白，避免把多行描述原样写进标题 */
function normalizeText(value: string): string {
  return value.replace(/\s+/g, ' ').trim()
}

function truncate(value: string, max: number): string {
  const text = normalizeText(value)
  if (text.length <= max) return text
  return `${text.slice(0, max - 1)}…`
}

export function buildDeepTodoDraft(input: DeepTodoDraftInput): CreateTodoInput {
  const question = normalizeText(input.question)
  if (!question) throw new Error('缺少原始问题，暂时无法加入行动')

  const step = normalizeText(input.nextStep)
  if (!step) throw new Error('请先选择一条下一步')

  const title = normalizeText(input.edits?.title ?? '') || step
  const nextAction = normalizeText(input.edits?.nextAction ?? '') || step

  return {
    title: truncate(title, TITLE_MAX),
    goal: truncate(question, GOAL_MAX),
    nextAction: truncate(nextAction, NEXT_ACTION_MAX),
    dueDate: null,
    sourceType: 'deep',
  }
}
