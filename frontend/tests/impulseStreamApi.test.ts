import assert from 'node:assert/strict'
import { test } from 'node:test'
import { ApiError } from '../src/api/http.ts'
import { fetchImpulseReviewStream } from '../src/api/impulseStream.ts'
import type { ImpulseStreamEvent } from '../src/api/impulseStream.ts'

const encoder = new TextEncoder()

interface FetchCall {
  url: string
  init: RequestInit
}

function stubFetch(handler: (url: string, init: RequestInit) => Response | Promise<Response>) {
  const calls: FetchCall[] = []
  const original = globalThis.fetch
  globalThis.fetch = (async (input: unknown, init: unknown) => {
    const call: FetchCall = { url: String(input), init: (init ?? {}) as RequestInit }
    calls.push(call)
    return handler(call.url, call.init)
  }) as typeof fetch
  return {
    calls,
    restore: () => {
      globalThis.fetch = original
    },
  }
}

function responseFrom(chunks: Uint8Array[], init: ResponseInit = {}): Response {
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(chunk)
      controller.close()
    },
  })
  return new Response(body, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
    ...init,
  })
}

/** 按固定字节长度切块，用于制造任意网络分块边界 */
function toChunks(text: string, size: number): Uint8Array[] {
  const bytes = encoder.encode(text)
  const chunks: Uint8Array[] = []
  for (let index = 0; index < bytes.length; index += size) {
    chunks.push(bytes.slice(index, index + size))
  }
  return chunks
}

function frame(event: unknown): string {
  return `data: ${JSON.stringify(event)}\n\n`
}

function finalDto() {
  return {
    mode: 'impulse',
    acknowledgement: '先停一下，看看这件事的代价。',
    motive_summary: '推动你的可能既有真实需求，也有当下的情绪。',
    motives: [
      {
        id: 'm-1',
        statement: '你可能想尽快结束纠结。',
        basis: '你提到想马上决定。',
      },
    ],
    motives_note:
      '以上只是根据你的描述做出的可能推测，不是心理测评结论。如果你不认同，可以直接跳过。',
    costs: [
      {
        key: 'time',
        label: '时间成本',
        status: 'known',
        detail: '你提到要花不少时间。',
        to_verify: null,
      },
    ],
    unknowns: ['这笔钱占可支配资金的比例'],
    alternatives: [
      {
        id: 'a-1',
        title: '先放进清单观察几天',
        description: '暂时不付款。',
        validation_signal: '几天后仍能说出具体使用场景。',
      },
    ],
    cooling_period: {
      suggested_days: 3,
      rationale: '金额不高，三天足够。',
      during_period: ['记录想起它的次数。'],
      revisit_conditions: ['三天后仍想买。'],
    },
    needs_clarification: false,
    clarifying_question: null,
    risk_notice: null,
    result_source: 'ai',
  }
}

function completeStream(): string {
  return [
    frame({ type: 'mode', needs_clarification: false }),
    frame({ type: 'section_start', section: 'acknowledgement', index: null }),
    frame({
      type: 'section_delta',
      section: 'acknowledgement',
      index: null,
      field: null,
      delta: '先停',
      provisional: false,
    }),
    frame({
      type: 'section_complete',
      section: 'acknowledgement',
      index: null,
      data: '先停一下，看看这件事的代价。',
      provisional: false,
    }),
    frame({ type: 'analysis_ready', data: finalDto() }),
    frame({ type: 'analysis_complete', data: finalDto() }),
    'data: [DONE]\n\n',
  ].join('')
}

test('normal stream dispatches events and returns final result', async () => {
  const events: ImpulseStreamEvent[] = []
  const { calls, restore } = stubFetch(() => responseFrom(toChunks(completeStream(), 4096)))
  try {
    const result = await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )

    assert.equal(calls.length, 1)
    assert.equal(calls[0].url, '/api/v1/decisions/impulse-review/stream')
    assert.equal(calls[0].init.method, 'POST')
    assert.equal(calls[0].init.credentials, 'include')
    assert.deepEqual(JSON.parse(String(calls[0].init.body)), { question: '我想马上买一台相机' })

    assert.deepEqual(
      events.map((event) => event.type),
      ['mode', 'section_start', 'section_delta', 'section_complete', 'analysis_ready'],
    )
    assert.equal(result.mode, 'impulse')
    assert.equal(result.acknowledgement, '先停一下，看看这件事的代价。')
    assert.equal(result.motives[0].id, 'm-1')
    assert.equal(result.costs[0].toVerify, null)
    assert.equal(result.alternatives[0].validationSignal, '几天后仍能说出具体使用场景。')
    assert.equal(result.coolingPeriod.suggestedDays, 3)
    assert.equal(result.riskNotice, undefined)
    assert.equal(result.resultSource, 'ai')
  } finally {
    restore()
  }
})

test('one SSE message split across many network chunks', async () => {
  const events: ImpulseStreamEvent[] = []
  const { restore } = stubFetch(() => responseFrom(toChunks(completeStream(), 7)))
  try {
    const result = await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )
    assert.equal(events.length, 5)
    assert.equal(result.motiveSummary, '推动你的可能既有真实需求，也有当下的情绪。')
  } finally {
    restore()
  }
})

test('one chunk containing multiple SSE messages', async () => {
  const events: ImpulseStreamEvent[] = []
  const { restore } = stubFetch(() => responseFrom([encoder.encode(completeStream())]))
  try {
    const result = await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )
    assert.deepEqual(
      events.map((event) => event.type),
      ['mode', 'section_start', 'section_delta', 'section_complete', 'analysis_ready'],
    )
    assert.equal(result.coolingPeriod.rationale, '金额不高，三天足够。')
  } finally {
    restore()
  }
})

test('multi-byte chinese characters split across chunks are decoded correctly', async () => {
  const events: ImpulseStreamEvent[] = []
  const { restore } = stubFetch(() => responseFrom(toChunks(completeStream(), 5)))
  try {
    const result = await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )
    const deltas = events
      .filter((event) => event.type === 'section_delta')
      .map((event) => (event.type === 'section_delta' ? event.delta : ''))
    assert.deepEqual(deltas, ['先停'])
    assert.equal(result.acknowledgement, '先停一下，看看这件事的代价。')
    assert.equal(result.unknowns[0], '这笔钱占可支配资金的比例')
  } finally {
    restore()
  }
})

test('handles CRLF frames including a split between CR and LF', async () => {
  const events: ImpulseStreamEvent[] = []
  const crlfText =
    `data: ${JSON.stringify({ type: 'mode', needs_clarification: false })}\r\n\r\n` +
    `data: ${JSON.stringify({ type: 'analysis_complete', data: finalDto() })}\r\n\r\n` +
    'data: [DONE]\n\n'
  const bytes = encoder.encode(crlfText)
  // 切在 CR 与 LF 之间，验证跨 chunk 的换行归一
  const splitAt = crlfText.indexOf('\r') + 1
  const chunks = [bytes.slice(0, splitAt), bytes.slice(splitAt)]
  const { restore } = stubFetch(() => responseFrom(chunks))
  try {
    const result = await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )
    assert.deepEqual(events.map((event) => event.type), ['mode'])
    assert.equal(result.needsClarification, false)
  } finally {
    restore()
  }
})

test('heartbeat comments are ignored', async () => {
  const events: ImpulseStreamEvent[] = []
  const text =
    ': heartbeat\n\n' +
    frame({ type: 'mode', needs_clarification: false }) +
    ': heartbeat\n\n' +
    frame({ type: 'analysis_complete', data: finalDto() }) +
    ': heartbeat\n\n' +
    'data: [DONE]\n\n'
  const { restore } = stubFetch(() => responseFrom(toChunks(text, 11)))
  try {
    const result = await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )
    assert.deepEqual(events.map((event) => event.type), ['mode'])
    assert.equal(result.acknowledgement, '先停一下，看看这件事的代价。')
  } finally {
    restore()
  }
})

test('section_delta payload is forwarded unchanged', async () => {
  const events: ImpulseStreamEvent[] = []
  const delta = {
    type: 'section_delta',
    section: 'motives',
    index: 0,
    field: 'statement',
    delta: '你可能',
    provisional: false,
  }
  const text =
    frame(delta) + frame({ type: 'analysis_complete', data: finalDto() }) + 'data: [DONE]\n\n'
  const { restore } = stubFetch(() => responseFrom([encoder.encode(text)]))
  try {
    await fetchImpulseReviewStream(
      { question: '我想马上买一台相机' },
      { onEvent: (event) => events.push(event) },
    )
    assert.deepEqual(events, [delta])
  } finally {
    restore()
  }
})

test('analysis_ready alone is not a final result', async () => {
  const events: ImpulseStreamEvent[] = []
  const text =
    frame({ type: 'mode', needs_clarification: false }) +
    frame({ type: 'analysis_ready', data: finalDto() })
  const { restore } = stubFetch(() => responseFrom([encoder.encode(text)]))
  try {
    await assert.rejects(
      fetchImpulseReviewStream(
        { question: '我想马上买一台相机' },
        { onEvent: (event) => events.push(event) },
      ),
      (error: unknown) =>
        error instanceof ApiError &&
        error.code === 'AI_INVALID_RESPONSE' &&
        error.message === 'AI 未返回完整分析结果，请稍后重试',
    )
    assert.deepEqual(events.map((event) => event.type), ['mode', 'analysis_ready'])
  } finally {
    restore()
  }
})

test('analysis_complete followed by [DONE] resolves successfully', async () => {
  const { restore } = stubFetch(() =>
    responseFrom([encoder.encode(frame({ type: 'analysis_complete', data: finalDto() }) + 'data: [DONE]\n\n')]),
  )
  try {
    const result = await fetchImpulseReviewStream({ question: '我想马上买一台相机' })
    assert.equal(result.mode, 'impulse')
    assert.equal(result.resultSource, 'ai')
  } finally {
    restore()
  }
})

test('missing analysis_complete rejects even when [DONE] arrives', async () => {
  const text =
    frame({ type: 'mode', needs_clarification: false }) +
    frame({ type: 'analysis_ready', data: finalDto() }) +
    'data: [DONE]\n\n'
  const { restore } = stubFetch(() => responseFrom([encoder.encode(text)]))
  try {
    await assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }),
      (error: unknown) => error instanceof ApiError && error.code === 'AI_INVALID_RESPONSE',
    )
  } finally {
    restore()
  }
})

test('early [DONE] without analysis_complete rejects', async () => {
  const text =
    frame({ type: 'mode', needs_clarification: false }) + 'data: [DONE]\n\n'
  const { restore } = stubFetch(() => responseFrom(toChunks(text, 3)))
  try {
    await assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }),
      (error: unknown) =>
        error instanceof ApiError &&
        error.code === 'AI_INVALID_RESPONSE' &&
        error.message === 'AI 未返回完整分析结果，请稍后重试',
    )
  } finally {
    restore()
  }
})

test('error event becomes an identifiable ApiError', async () => {
  const text = frame({
    type: 'error',
    error: { code: 'AI_TIMEOUT', message: 'AI 响应超时，请稍后重试' },
  })
  const { restore } = stubFetch(() => responseFrom([encoder.encode(text)]))
  try {
    await assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }),
      (error: unknown) =>
        error instanceof ApiError &&
        error.status === 504 &&
        error.code === 'AI_TIMEOUT' &&
        error.message === 'AI 响应超时，请稍后重试',
    )
  } finally {
    restore()
  }
})

test('HTTP error before streaming reuses unified error payload', async () => {
  const { calls, restore } = stubFetch(
    () =>
      new Response(
        JSON.stringify({
          success: false,
          data: null,
          error: { code: 'AI_DISABLED', message: 'DeepSeek 流式服务未配置完整' },
          request_id: 'req-1',
        }),
        { status: 503, headers: { 'Content-Type': 'application/json' } },
      ),
  )
  try {
    await assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }),
      (error: unknown) =>
        error instanceof ApiError &&
        error.status === 503 &&
        error.code === 'AI_DISABLED' &&
        error.message === 'DeepSeek 流式服务未配置完整',
    )
    assert.equal(calls.length, 1)
  } finally {
    restore()
  }
})

test('AbortSignal keeps cancellation semantics', async () => {
  const controller = new AbortController()
  const stream = new ReadableStream<Uint8Array>({
    start(controllerStream) {
      controllerStream.enqueue(
        encoder.encode(frame({ type: 'mode', needs_clarification: false })),
      )
    },
  })
  const { restore } = stubFetch(() => new Response(stream, { status: 200 }))
  try {
    const pending = assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }, { signal: controller.signal }),
      (error: unknown) =>
        typeof error === 'object' &&
        error !== null &&
        (error as { name?: unknown }).name === 'AbortError' &&
        (error as { message?: unknown }).message === '请求已取消',
    )
    setTimeout(() => controller.abort(), 0)
    await pending
  } finally {
    restore()
  }
})

test('malformed JSON frame rejects', async () => {
  const text =
    'data: {"type":"mode","needs_clarification":false}\n\n' + 'data: {"type":\n\n'
  const { restore } = stubFetch(() => responseFrom([encoder.encode(text)]))
  try {
    await assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }),
      (error: unknown) => error instanceof ApiError && error.code === 'AI_INVALID_RESPONSE',
    )
  } finally {
    restore()
  }
})

test('unterminated SSE frame rejects instead of pretending success', async () => {
  const text =
    frame({ type: 'analysis_complete', data: finalDto() }) + 'data: {"type":"analysis_ready"'
  const { restore } = stubFetch(() => responseFrom(toChunks(text, 13)))
  try {
    await assert.rejects(
      fetchImpulseReviewStream({ question: '我想马上买一台相机' }),
      (error: unknown) =>
        error instanceof ApiError &&
        error.code === 'AI_INVALID_RESPONSE' &&
        error.message === 'AI 未返回完整分析结果，请稍后重试',
    )
  } finally {
    restore()
  }
})

test('supplement is only sent when provided', async () => {
  const { calls, restore } = stubFetch(() =>
    responseFrom([
      encoder.encode(
        frame({ type: 'analysis_complete', data: finalDto() }) + 'data: [DONE]\n\n',
      ),
    ]),
  )
  try {
    await fetchImpulseReviewStream({ question: '我想马上买一台相机', supplement: '预算 5000 元' })
    await fetchImpulseReviewStream({ question: '我想马上买一台相机' })
    assert.deepEqual(JSON.parse(String(calls[0].init.body)), {
      question: '我想马上买一台相机',
      supplement: '预算 5000 元',
    })
    assert.deepEqual(JSON.parse(String(calls[1].init.body)), { question: '我想马上买一台相机' })
  } finally {
    restore()
  }
})
