/**
 * 深度思考 AI 接口适配：后端统一返回 snake_case，这里转换为前端类型。
 * 不做 Mock 兜底，失败时由调用方展示明确错误。
 */

import { ApiError, BASE_PATH, request } from './http'
import type { DeepMessage, DeepSummary } from '../types/deepTalk'

interface DeepAIResponse {
  content?: string
  summary?: {
    tendency: string
    reasons: string[]
    uncertainties: string[]
    next_steps: string[]
    staged_plan: string | null
  }
}

function toHistory(messages: DeepMessage[]) {
  return messages.map((message) => ({ role: message.role, content: message.content }))
}

async function callDeepAI(
  intent: 'opening' | 'reply' | 'summary',
  question: string,
  messages: DeepMessage[],
): Promise<DeepAIResponse> {
  const { data } = await request<DeepAIResponse>('/ai/deep/reply', {
    method: 'POST',
    body: { intent, question, messages: toHistory(messages) },
  })
  return data
}

/** 阶段性总结 */
export async function fetchDeepSummary(
  question: string,
  messages: DeepMessage[],
): Promise<DeepSummary> {
  const data = await callDeepAI('summary', question, messages)
  if (!data.summary) throw new Error('AI 未返回总结内容')
  return {
    tendency: data.summary.tendency,
    reasons: data.summary.reasons,
    uncertainties: data.summary.uncertainties,
    nextSteps: data.summary.next_steps,
    stagedPlan: data.summary.staged_plan,
  }
}

export interface StreamDeepReplyOptions {
  signal?: AbortSignal
  onDelta?: (delta: string) => void
}

/**
 * 流式文本：读取 SSE 增量并回调；失败时抛出 ApiError，不做 Mock 兜底。
 * 事件格式：data: {"delta": "..."} / data: {"error": {...}} / data: [DONE]
 * opening 与 reply 共用同一套解析；summary 不走这里。
 */
async function streamDeep(
  intent: 'opening' | 'reply',
  question: string,
  messages: DeepMessage[],
  options: StreamDeepReplyOptions = {},
): Promise<string> {
  let response: Response
  try {
    response = await fetch(`${BASE_PATH}/ai/deep/reply`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        intent,
        question,
        messages: toHistory(messages),
        stream: true,
      }),
      signal: options.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(0, 'NETWORK_ERROR', '网络连接失败，请稍后重试')
  }

  if (!response.ok) {
    let payload: { error?: { code?: string; message?: string } } | null = null
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
    throw new ApiError(
      response.status,
      payload?.error?.code ?? 'UNKNOWN_ERROR',
      payload?.error?.message ?? '请求没有成功，请稍后重试',
    )
  }

  if (!response.body) {
    throw new ApiError(502, 'AI_INVALID_RESPONSE', 'AI 未返回流式内容，请稍后重试')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let full = ''
  let finished = false

  try {
    while (!finished) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      buffer = buffer.replace(/\r\n/g, '\n')

      let boundary = buffer.indexOf('\n\n')
      while (boundary >= 0) {
        const rawEvent = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)

        for (const line of rawEvent.split('\n')) {
          const trimmed = line.trim()
          if (!trimmed.startsWith('data:')) continue
          const data = trimmed.slice(5).trim()
          if (!data) continue
          if (data === '[DONE]') {
            finished = true
            break
          }

          let parsed: { delta?: string; error?: { code?: string; message?: string } }
          try {
            parsed = JSON.parse(data)
          } catch {
            continue
          }

          if (parsed.error) {
            throw new ApiError(
              502,
              parsed.error.code ?? 'AI_UPSTREAM_ERROR',
              parsed.error.message ?? 'AI 输出中断，请重试',
            )
          }
          if (parsed.delta) {
            full += parsed.delta
            options.onDelta?.(parsed.delta)
          }
        }

        if (finished) break
        boundary = buffer.indexOf('\n\n')
      }
    }
  } finally {
    reader.releaseLock()
  }

  if (!full) {
    throw new ApiError(502, 'AI_INVALID_RESPONSE', 'AI 未返回有效内容，请重试')
  }
  return full
}

/** 开场流式：复述理解 + 第一个问题，逐步显示 */
export async function streamDeepOpening(
  question: string,
  options: StreamDeepReplyOptions = {},
): Promise<string> {
  return streamDeep('opening', question, [], options)
}

/** 用户发言后的一轮助手回复，逐步显示 */
export async function streamDeepReply(
  question: string,
  messages: DeepMessage[],
  options: StreamDeepReplyOptions = {},
): Promise<string> {
  return streamDeep('reply', question, messages, options)
}
