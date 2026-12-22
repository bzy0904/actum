/**
 * GrowthCard 接口适配：把后端 snake_case 响应转换为前端 GrowthCardRecord。
 * 业务组件只依赖 camelCase 字段，不直接使用后端命名。
 */

import { request } from './http'
import type { GrowthCardRecord } from '../types/growth'

interface GrowthCardDto {
  id: string
  source_todo_id: string
  name: string
  source_project: string
  completed_at: string
  achievement: string
  reflection: string
  proof_link: string | null
}

export interface CreateGrowthCardInput {
  sourceTodoId: string
  name: string
  achievement: string
  reflection: string
}

/** 编辑能力卡片：只提交需要修改的字段 */
export interface UpdateGrowthCardInput {
  id: string
  name?: string
  achievement?: string
  reflection?: string
  /** null 表示清除证明链接 */
  proofLink?: string | null
}

function toGrowthCardRecord(dto: GrowthCardDto): GrowthCardRecord {
  return {
    id: dto.id,
    sourceTodoId: dto.source_todo_id,
    name: dto.name,
    sourceProject: dto.source_project,
    completedAt: dto.completed_at,
    achievement: dto.achievement,
    reflection: dto.reflection,
    proofLink: dto.proof_link,
  }
}

/** 读取当前会话的成长卡片；后端已按完成时间倒序返回 */
export async function fetchGrowthCards(): Promise<GrowthCardRecord[]> {
  const { data } = await request<{ items: GrowthCardDto[] }>('/growth-cards')
  return data.items.map(toGrowthCardRecord)
}

/**
 * 为已完成的行动创建成长卡片。
 * 同一行动重复提交时后端返回已有卡片（200），不会重复创建。
 */
export async function createGrowthCard(
  input: CreateGrowthCardInput,
): Promise<GrowthCardRecord> {
  const { data } = await request<GrowthCardDto>('/growth-cards', {
    method: 'POST',
    body: {
      source_todo_id: input.sourceTodoId,
      name: input.name,
      achievement: input.achievement,
      reflection: input.reflection,
    },
  })
  return toGrowthCardRecord(data)
}

/** 编辑当前会话拥有的能力卡片；只传需要修改的字段 */
export async function updateGrowthCard(
  input: UpdateGrowthCardInput,
): Promise<GrowthCardRecord> {
  const body: Record<string, unknown> = {}
  if (input.name !== undefined) body.name = input.name
  if (input.achievement !== undefined) body.achievement = input.achievement
  if (input.reflection !== undefined) body.reflection = input.reflection
  if (input.proofLink !== undefined) body.proof_link = input.proofLink

  const { data } = await request<GrowthCardDto>(`/growth-cards/${input.id}`, {
    method: 'PATCH',
    body,
  })
  return toGrowthCardRecord(data)
}

/** 物理删除当前会话拥有的能力卡片；来源行动记录不受影响 */
export async function deleteGrowthCard(id: string): Promise<void> {
  await request<{ id: string }>(`/growth-cards/${id}`, { method: 'DELETE' })
}
