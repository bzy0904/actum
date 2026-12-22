/**
 * 冲动拦截流式 SSE 接口层：只负责读取与事件分发，不承载页面状态。
 *
 * 协议与后端 Stage B+ 实际输出一致：
 * - 分节事件直接作为 data JSON：section_start / section_delta / section_complete
 * - 另有 mode / clarification_required / analysis_ready
 * - 成功终态是 analysis_complete，之后才允许 [DONE]
 * - 失败为 {"type":"error","error":{"code","message"}}
 * - 心跳是 SSE 注释帧（": heartbeat"），不参与业务
 *
 * 说明：相对导入显式带 .ts 后缀，因为前端测试由 Node 原生类型剥离直接跑源码，
 * Node ESM 不做无后缀补全；项目 tsconfig 已开启 allowImportingTsExtensions。
 */

import { ApiError, BASE_PATH } from './http.ts'
import { toImpulseInterceptionResult } from './impulseReview.ts'
import type { ImpulseInterceptionDto } from './impulseReview.ts'
import type { ImpulseInterceptionResult } from '../types/impulseInterception'

export interface ImpulseStreamRequest {
  question: string
  supplement?: string
}

export interface ImpulseSectionStartEvent {
  type: 'section_start'
  section: string
  index: number | null
}

export interface ImpulseSectionDeltaEvent {
  type: 'section_delta'
  section: string
  index: number | null
  field: string | null
  delta: string
  provisional: boolean
}

export interface ImpulseSectionCompleteEvent {
  type: 'section_complete'
  section: string
  index: number | null
  data: unknown
  provisional: boolean
}

export interface ImpulseModeEvent {
  type: 'mode'
  needs_clarification: boolean
}

export interface ImpulseClarificationEvent {
  type: 'clarification_required'
  data: {
    needs_clarification: boolean
    clarifying_question: string | null
    risk_notice: string | null
  }
}

export interface ImpulseAnalysisReadyEvent {
  type: 'analysis_ready'
  data: Record<string, unknown>
}

/** 会交给 onEvent 的中间事件；analysis_complete / error / [DONE] 不在此列 */
export type ImpulseStreamEvent =
  | ImpulseSectionStartEvent
  | ImpulseSectionDeltaEvent
  | ImpulseSectionCompleteEvent
  | ImpulseModeEvent
  | ImpulseClarificationEvent
  | ImpulseAnalysisReadyEvent

export interface ImpulseStreamOptions {
  signal?: AbortSignal
  onEvent?: (event: ImpulseStreamEvent) => void
}

const STREAM_PATH = '/decisions/impulse-review/stream'
const INVALID_RESPONSE_MESSAGE = 'AI 返回的内容格式不正确，请稍后重试'
const MISSING_RESULT_MESSAGE = 'AI 未返回完整分析结果，请稍后重试'

function invalidResponse(message = INVALID_RESPONSE_MESSAGE): ApiError {
  return new ApiError(502, 'AI_INVALID_RESPONSE', message)
}

function isAbortError(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    (error as { name?: unknown }).name === 'AbortError'
  )
}

function abortError(): DOMException {
  return new DOMException('请求已取消', 'AbortError')
}

function toIndex(value: unknown): number | null {
  return typeof value === 'number' ? value : null
}

function toRecord(value: unknown): Record<string, unknown> {
  if (typeof value !== 'object' || value === null) throw invalidResponse()
  return value as Record<string, unknown>
}

/** 把单个 data JSON 映射为可分发事件；非业务事件返回 null */
function toStreamEvent(raw: unknown): ImpulseStreamEvent | null {
  const event = toRecord(raw)
  switch (event.type) {
    case 'section_start':
      if (typeof event.section !== 'string') throw invalidResponse()
      return { type: 'section_start', section: event.section, index: toIndex(event.index) }
    case 'section_delta':
      if (typeof event.section !== 'string' || typeof event.delta !== 'string') {
        throw invalidResponse()
      }
      return {
        type: 'section_delta',
        section: event.section,
        index: toIndex(event.index),
        field: typeof event.field === 'string' ? event.field : null,
        delta: event.delta,
        provisional: event.provisional === true,
      }
    case 'section_complete':
      if (typeof event.section !== 'string' || event.data === undefined) {
        throw invalidResponse()
      }
      return {
        type: 'section_complete',
        section: event.section,
        index: toIndex(event.index),
        data: event.data,
        provisional: event.provisional === true,
      }
    case 'mode':
      if (typeof event.needs_clarification !== 'boolean') throw invalidResponse()
      return { type: 'mode', needs_clarification: event.needs_clarification }
    case 'clarification_required': {
      const data = toRecord(event.data)
      return {
        type: 'clarification_required',
        data: {
          needs_clarification: data.needs_clarification === true,
          clarifying_question:
            typeof data.clarifying_question === 'string' ? data.clarifying_question : null,
          risk_notice: typeof data.risk_notice === 'string' ? data.risk_notice : null,
        },
      }
    }
    case 'analysis_ready':
      return { type: 'analysis_ready', data: toRecord(event.data) }
    default:
      return null
  }
}

/** 统一换行；先处理 CRLF 再处理孤立 CR，跨 chunk 拆分也能在追加后归一 */
function normalizeNewlines(text: string): string {
  return text.replace(/\r\n/g, '\n').replace(/\r/g, '\n')
}

/** 取出一个 SSE 帧里的 data；注释帧与空帧返回 null */
function readFrameData(frame: string): string | null {
  const lines: string[] = []
  for (const line of frame.split('\n')) {
    if (line === '' || line.startsWith(':')) continue
    if (!line.startsWith('data:')) continue
    const value = line.slice(5)
    lines.push(value.startsWith(' ') ? value.slice(1) : value)
  }
  const data = lines.join('\n')
  return data === '' ? null : data
}

/** 读取一段网络数据；AbortSignal 触发时立即以 AbortError 结束，不静默等待 */
async function readWithSignal(
  reader: ReadableStreamDefaultReader<Uint8Array>,
  signal?: AbortSignal,
): Promise<ReadableStreamReadResult<Uint8Array>> {
  if (!signal) return reader.read()
  if (signal.aborted) throw abortError()
  return await new Promise<ReadableStreamReadResult<Uint8Array>>((resolve, reject) => {
    const cleanup = () => signal.removeEventListener('abort', onAbort)
    const onAbort = () => {
      cleanup()
      reject(abortError())
    }
    signal.addEventListener('abort', onAbort, { once: true })
    reader.read().then(
      (result) => {
        cleanup()
        resolve(result)
      },
      (error) => {
        cleanup()
        reject(error)
      },
    )
  })
}

/**
 * 请求一次冲动拦截流式分析。
 * 中间事件经 onEvent 回调；只有 analysis_complete + [DONE] 都到达才返回最终结果。
 */
export async function fetchImpulseReviewStream(
  payload: ImpulseStreamRequest,
  options: ImpulseStreamOptions = {},
): Promise<ImpulseInterceptionResult> {
  const { signal, onEvent } = options
  const body: ImpulseStreamRequest = { question: payload.question }
  if (payload.supplement) body.supplement = payload.supplement

  let response: Response
  try {
    response = await fetch(`${BASE_PATH}${STREAM_PATH}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream' },
      body: JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (isAbortError(error)) throw error
    throw new ApiError(0, 'NETWORK_ERROR', '网络连接失败，请稍后重试')
  }

  if (!response.ok) {
    let payloadError: {
      error?: { code?: string; message?: string; details?: unknown }
    } | null = null
    try {
      payloadError = await response.json()
    } catch {
      payloadError = null
    }
    throw new ApiError(
      response.status,
      payloadError?.error?.code ?? 'UNKNOWN_ERROR',
      payloadError?.error?.message ?? '请求没有成功，请稍后重试',
      payloadError?.error?.details,
    )
  }

  if (!response.body) {
    throw invalidResponse('AI 未返回流式内容，请稍后重试')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let result: ImpulseInterceptionResult | null = null
  let doneReceived = false

  try {
    while (!doneReceived) {
      const { done, value } = await readWithSignal(reader, signal)
      if (done) break
      buffer = normalizeNewlines(buffer + decoder.decode(value, { stream: true }))

      let boundary = buffer.indexOf('\n\n')
      while (boundary >= 0) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const data = readFrameData(frame)

        if (data === '[DONE]') {
          if (result === null) throw invalidResponse(MISSING_RESULT_MESSAGE)
          doneReceived = true
          break
        }

        if (data !== null) {
          let parsed: unknown
          try {
            parsed = JSON.parse(data)
          } catch {
            throw invalidResponse()
          }
          const event = toRecord(parsed)

          if (event.type === 'error') {
            const error = toRecord(event.error)
            const code = typeof error.code === 'string' ? error.code : 'AI_UPSTREAM_ERROR'
            const message = typeof error.message === 'string' ? error.message : 'AI 输出中断，请重试'
            throw new ApiError(code === 'AI_TIMEOUT' ? 504 : 502, code, message)
          }

          if (event.type === 'analysis_complete') {
            if (event.data === undefined) throw invalidResponse()
            try {
              result = toImpulseInterceptionResult(event.data as ImpulseInterceptionDto)
            } catch {
              throw invalidResponse()
            }
          } else {
            const streamEvent = toStreamEvent(event)
            if (streamEvent) onEvent?.(streamEvent)
          }
        }

        boundary = buffer.indexOf('\n\n')
      }
    }
  } finally {
    // 正常结束、异常、超时与取消都关闭读取，避免连接悬挂
    try {
      await reader.cancel()
    } catch {
      // 已关闭或已取消时忽略
    }
    try {
      reader.releaseLock()
    } catch {
      // 仍有未结算的读取时忽略，连接已被 cancel
    }
  }

  if (result === null || !doneReceived) {
    throw invalidResponse(MISSING_RESULT_MESSAGE)
  }
  return result
}
