/**
 * Progress 接口适配：进展通过独立子资源接口按需读取与新增。
 * 业务组件只依赖 TodoProgressEntry，不直接使用后端字段名。
 */

import { request } from './http'
import type { TodoProgressEntry } from '../types/todo'

interface ProgressDto {
  id: string
  todo_id: string
  summary: string
  obstacle: string | null
  next_step: string | null
  occurred_at: string
  created_at: string
  expires_at: string
}

export interface CreateProgressInput {
  summary: string
  obstacle?: string
  nextStep?: string
}

/** ISO 时间 → “11 月 30 日”；无法识别时原样返回 */
function formatProgressDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日`
}

function toProgressEntry(dto: ProgressDto): TodoProgressEntry {
  return {
    id: dto.id,
    date: formatProgressDate(dto.occurred_at),
    summary: dto.summary,
    obstacle: dto.obstacle,
    nextStep: dto.next_step,
  }
}

export async function fetchTodoProgress(todoId: string): Promise<TodoProgressEntry[]> {
  const { data } = await request<{ items: ProgressDto[] }>(`/todos/${todoId}/progress`)
  return data.items.map(toProgressEntry)
}

export async function createTodoProgress(
  todoId: string,
  input: CreateProgressInput,
  idempotencyKey: string,
): Promise<TodoProgressEntry> {
  const body: { summary: string; obstacle?: string; next_step?: string } = {
    summary: input.summary,
  }
  const obstacle = input.obstacle?.trim()
  if (obstacle) body.obstacle = obstacle
  const nextStep = input.nextStep?.trim()
  if (nextStep) body.next_step = nextStep

  const { data } = await request<ProgressDto>(`/todos/${todoId}/progress`, {
    method: 'POST',
    headers: { 'Idempotency-Key': idempotencyKey },
    body,
  })
  return toProgressEntry(data)
}
