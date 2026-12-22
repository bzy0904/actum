/**
 * Todo 接口适配：把后端 snake_case 响应转换为前端 TodoItem。
 * 业务组件只依赖 TodoItem，不直接使用后端字段名。
 */

import { request } from './http'
import type { TodoItem, TodoStatus } from '../types/todo'

interface TodoDto {
  id: string
  source_type: string
  title: string
  goal: string
  next_action: string
  due_date: string | null
  status: TodoStatus
  stage_goal: { label: string; completed: number; total: number } | null
  status_note: string | null
  version: number
  created_at: string
  updated_at: string
  completed_at: string | null
  expires_at: string
}

export interface CreateTodoInput {
  title: string
  goal: string
  nextAction: string
  dueDate: string | null
  /** 待办来源；省略时沿用 quick，保持既有调用方行为不变 */
  sourceType?: string
}

/** "2026-12-15" → "12 月 15 日"；无法识别时原样返回 */
function formatDueDate(value: string | null): string | null {
  if (!value) return null
  const matched = value.match(/^\d{4}-(\d{2})-(\d{2})$/)
  if (!matched) return value
  return `${Number(matched[1])} 月 ${Number(matched[2])} 日`
}

function toTodoItem(dto: TodoDto): TodoItem {
  return {
    id: dto.id,
    title: dto.title,
    goal: dto.goal,
    nextAction: dto.next_action,
    dueDate: formatDueDate(dto.due_date),
    dueDateRaw: dto.due_date,
    status: dto.status,
    stageGoal: dto.stage_goal,
    // 进展通过独立子资源接口按需加载，Todo 列表不虚构内容
    progress: [],
    statusNote: dto.status_note,
    completedAt: dto.completed_at,
    version: dto.version,
    isMock: false,
  }
}

/** 完成时间：ISO → "2026 年 12 月 3 日"；无值或无法解析时返回 null / 原值 */
export function formatCompletedDate(value: string | null): string | null {
  if (!value) return null
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

export async function fetchTodos(): Promise<TodoItem[]> {
  const { data } = await request<{ items: TodoDto[] }>('/todos')
  return data.items.map(toTodoItem)
}

/** 只取已完成行动，用于「我的成长」的完成记录 */
export async function fetchCompletedTodos(): Promise<TodoItem[]> {
  const { data } = await request<{ items: TodoDto[] }>('/todos?status=done')
  return data.items.map(toTodoItem)
}

export async function createTodo(input: CreateTodoInput, idempotencyKey: string): Promise<TodoItem> {
  const { data } = await request<TodoDto>('/todos', {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body: {
      title: input.title,
      goal: input.goal,
      next_action: input.nextAction,
      due_date: input.dueDate,
      source_type: input.sourceType,
    },
  })
  return toTodoItem(data)
}

export interface UpdateTodoInput {
  title: string
  goal: string
  nextAction: string
  dueDate: string | null
}

/** 编辑行动的基本字段；不改变状态、阶段目标或复盘，并沿用乐观锁 */
export async function updateTodo(
  id: string,
  input: UpdateTodoInput,
  version: number,
): Promise<TodoItem> {
  const { data } = await request<TodoDto>(`/todos/${id}`, {
    method: 'PATCH',
    headers: { 'If-Match': `"${version}"` },
    body: {
      title: input.title,
      goal: input.goal,
      next_action: input.nextAction,
      due_date: input.dueDate,
    },
  })
  return toTodoItem(data)
}

/** 删除一条行动；失败时由统一 request 错误处理抛出，调用方保留原列表 */
export async function deleteTodo(id: string): Promise<void> {
  await request<{ id: string }>(`/todos/${id}`, { method: 'DELETE' })
}

/**
 * 修改状态；进入 paused / dropped 时必须提供非空说明。
 * statusNote 省略时不发送该字段，交由后端沿用或派生清空规则。
 */
export async function patchTodoStatus(
  id: string,
  status: TodoStatus,
  version: number,
  statusNote?: string,
): Promise<TodoItem> {
  const body: { status: TodoStatus; status_note?: string } = { status }
  if (statusNote !== undefined) {
    body.status_note = statusNote
  }
  const { data } = await request<TodoDto>(`/todos/${id}`, {
    method: 'PATCH',
    headers: { 'If-Match': `"${version}"` },
    body,
  })
  return toTodoItem(data)
}
