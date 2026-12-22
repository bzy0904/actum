<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import BaseInput from '../components/base/BaseInput.vue'
import BaseTextarea from '../components/base/BaseTextarea.vue'
import ConfirmDialog from '../components/base/ConfirmDialog.vue'
import EmptyState from '../components/base/EmptyState.vue'
import ErrorState from '../components/base/ErrorState.vue'
import LoadingState from '../components/base/LoadingState.vue'
import LeafSprig from '../components/decor/LeafSprig.vue'
import { toErrorMessage } from '../api/http'
import { createDecision } from '../api/decisions'
import { fetchDeepSummary, streamDeepOpening, streamDeepReply } from '../api/deepTalk'
import { useTodoStore } from '../composables/useTodoStore'
import { useAuth } from '../composables/useAuth'
import { buildDeepTodoDraft } from '../data/deepTodoDraft'
import {
  clearDraft,
  isDraftFor,
  loadDraft,
  saveDraft,
  type DeepDraft,
} from '../utils/deepDraft'
import type { DeepMessage, DeepSummary } from '../types/deepTalk'

type PageStatus = 'empty' | 'loading' | 'ready' | 'error'

const route = useRoute()
const router = useRouter()

/** 路由 query.q 的原始问题 */
const question = ref('')
/** 页面主状态 */
const status = ref<PageStatus>('empty')
/** 当前对话消息 */
const messages = ref<DeepMessage[]>([])
/** 输入草稿 */
const draft = ref('')
/** 助手正在生成回复 */
const assistantWaiting = ref(false)
/** 发送失败提示 */
const sendError = ref('')
/** 开场加载失败提示 */
const errorMessage = ref('')

/** 是否已积累足够信息，可以生成阶段性总结 */
const canSummarize = ref(false)
/** 阶段性总结内容 */
const summary = ref<DeepSummary | null>(null)
/** 总结生成中 */
const summaryLoading = ref(false)
/** 总结失败提示 */
const summaryError = ref('')
/** 这次决定是否已保存到历史决定 */
const saved = ref(false)
/** 保存中 */
const saving = ref(false)
/** 保存失败提示 */
const saveError = ref('')

/** 保存幂等键：内容变化时更换，网络失败重试沿用原键 */
let decisionKey = ''
let decisionKeySignature = ''

/** 「加入我的行动」面板：选中下标、可编辑字段与提交状态 */
const actionOpen = ref(false)
const actionStepIndex = ref(0)
const actionTitle = ref('')
const actionNext = ref('')
const actionSubmitting = ref(false)
const actionError = ref('')
const actionAdded = ref(false)

const { createTodo } = useTodoStore()
const { user } = useAuth()

/**
 * 本次页面会话的草稿归属。挂载时固定，避免退出登录后的卸载保存
 * 把旧账号内容写进匿名或新账号的草稿。
 */
const draftOwnerId = user.value?.id ?? null

/** 建待办的幂等键：内容变化时更换，网络失败重试沿用原键 */
let actionKey = ''
let actionKeySignature = ''

const timelineRef = ref<HTMLElement | null>(null)
const summarySectionRef = ref<HTMLElement | null>(null)
const composerRef = ref<HTMLElement | null>(null)

// ---- localStorage 草稿恢复 ----

/** 进入页面时发现的旧草稿；需要用户选择是否恢复 */
const resumeDraft = ref<DeepDraft | null>(null)
/** 草稿恢复提示弹窗开着 */
const showResumeDialog = ref(false)

/**
 * 会话标识：同页面内切换问题时递增，
 * 让旧会话的异步结果无法写进新会话。
 */
let conversationToken = 0
let userMessageSeq = 0

/** 当前流式请求；切换会话、离开页面时中断 */
let activeStream: AbortController | null = null
/** 正在流式输出的助手消息 id，用于中断后的清理 */
let streamingMessageId: string | null = null

function abortActiveStream() {
  if (activeStream) {
    activeStream.abort()
    activeStream = null
  }
}

const canSend = computed(
  () => status.value === 'ready' && !assistantWaiting.value && draft.value.trim().length > 0,
)

async function scrollToBottom() {
  await nextTick()
  const el = timelineRef.value
  if (!el) return
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  el.scrollTo({ top: el.scrollHeight, behavior: reduceMotion ? 'auto' : 'smooth' })
}

function resetConversation() {
  conversationToken += 1
  abortActiveStream()
  streamingMessageId = null
  messages.value = []
  draft.value = ''
  assistantWaiting.value = false
  sendError.value = ''
  errorMessage.value = ''
  canSummarize.value = false
  summary.value = null
  summaryLoading.value = false
  summaryError.value = ''
  saved.value = false
  saving.value = false
  saveError.value = ''
  decisionKey = ''
  decisionKeySignature = ''
  resetActionPanel()
}

/**
 * 只清除属于当前问题的草稿。
 * 进入新问题时，不能把另一个问题的旧草稿一并删掉。
 */
function clearCurrentDraft() {
  const stored = loadDraft(draftOwnerId)
  if (stored && stored.question.trim() !== question.value.trim()) return
  clearDraft(draftOwnerId)
}

/** 开场：助手复述理解，并提出第 1 个问题；流式逐步显示 */
async function loadOpening() {
  const token = ++conversationToken
  abortActiveStream()
  const controller = new AbortController()
  activeStream = controller

  const targetId = `assistant-opening-${token}`
  messages.value = [{ id: targetId, role: 'assistant', content: '', round: 1 }]
  streamingMessageId = targetId
  // 直接进入对话区，让 opening 内容在气泡里逐步显示
  status.value = 'ready'
  assistantWaiting.value = true
  errorMessage.value = ''

  const liveTarget = messages.value[messages.value.length - 1]

  try {
    const opening = await streamDeepOpening(question.value, {
      signal: controller.signal,
      onDelta: (delta) => {
        if (token !== conversationToken) return
        liveTarget.content += delta
        void scrollToBottom()
      },
    })
    if (token !== conversationToken) return
    liveTarget.content = opening
    void scrollToBottom()
  } catch (err) {
    if (token !== conversationToken) return
    if (controller.signal.aborted) return
    // 失败时移除未完成的开场消息，回到错误态
    messages.value = messages.value.filter((message) => message.id !== targetId)
    errorMessage.value = err instanceof Error && err.message
      ? err.message
      : '暂时无法开始这次对话，请稍后重试。'
    status.value = 'error'
  } finally {
    if (activeStream === controller) activeStream = null
    if (streamingMessageId === targetId) streamingMessageId = null
    if (token === conversationToken) assistantWaiting.value = false
  }
}

/**
 * 请求一轮助手回复。发送失败后重试时，用户消息已经在上方，
 * 因此这里只补助手回复，不重复添加用户消息。
 */
async function requestReply() {
  if (status.value !== 'ready' || assistantWaiting.value) return
  const token = conversationToken

  abortActiveStream()
  const controller = new AbortController()
  activeStream = controller

  assistantWaiting.value = true
  sendError.value = ''

  const assistantCount = messages.value.filter((message) => message.role === 'assistant').length
  const round = Math.max(2, assistantCount + 1)
  const targetId = `assistant-${token}-${round}`
  messages.value.push({ id: targetId, role: 'assistant', content: '', round })
  streamingMessageId = targetId

  // 必须通过数组中的响应式代理更新，直接改原始对象不会触发渲染
  const liveTarget = messages.value[messages.value.length - 1]

  // 历史不包含本次正在生成的空助手消息
  const history = messages.value.filter((message) => message.id !== targetId)

  try {
    const content = await streamDeepReply(question.value, history, {
      signal: controller.signal,
      onDelta: (delta) => {
        if (token !== conversationToken) return
        liveTarget.content += delta
        void scrollToBottom()
      },
    })
    if (token !== conversationToken) return
    liveTarget.content = content
    canSummarize.value = round >= 2
  } catch (err) {
    if (token !== conversationToken) return
    if (controller.signal.aborted) return
    // 失败时移除未完成的助手消息，避免重试后出现两条半截回复
    messages.value = messages.value.filter((message) => message.id !== targetId)
    sendError.value = err instanceof Error && err.message
      ? err.message
      : '这次回复没有生成成功，可以再试一次。'
  } finally {
    if (activeStream === controller) activeStream = null
    if (streamingMessageId === targetId) streamingMessageId = null
    if (token === conversationToken) assistantWaiting.value = false
  }
  void scrollToBottom()
}

async function send() {
  const text = draft.value.trim()
  if (!text || !canSend.value) return
  const lastRound = messages.value[messages.value.length - 1]?.round ?? 1
  userMessageSeq += 1
  messages.value.push({
    id: `user-local-${userMessageSeq}`,
    role: 'user',
    content: text,
    round: lastRound,
  })
  draft.value = ''
  void scrollToBottom()
  await requestReply()
}

/** Ctrl / ⌘ + Enter 发送，避免中文输入时 Enter 误发 */
function onKeydown(event: KeyboardEvent) {
  if (event.isComposing) return
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    void send()
  }
}

// ---- 阶段性总结：页面内展示，保存后写入历史决定 ----

async function scrollToSummary() {
  await nextTick()
  const el = summarySectionRef.value
  if (!el) return
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  el.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'nearest' })
}

async function generateSummary() {
  if (!canSummarize.value || summaryLoading.value) return
  const token = conversationToken
  summaryLoading.value = true
  summaryError.value = ''
  try {
    const data = await fetchDeepSummary(question.value, messages.value)
    if (token !== conversationToken) return
    summary.value = data
    saved.value = false
    saveError.value = ''
    decisionKey = ''
    decisionKeySignature = ''
    resetActionPanel()
    void scrollToSummary()
  } catch (err) {
    if (token !== conversationToken) return
    summaryError.value = err instanceof Error && err.message
      ? err.message
      : '总结没有生成成功，可以再试一次。'
  } finally {
    if (token === conversationToken) summaryLoading.value = false
  }
}

/** 继续讨论：回到输入区，保留已有总结 */
async function continueTalking() {
  await nextTick()
  const el = composerRef.value
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
  el?.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: 'nearest' })
  el?.querySelector('textarea')?.focus()
}

/** 保存决定：写入当前匿名会话的历史决定，不创建待办 */
async function saveDecision() {
  if (!summary.value || saving.value || saved.value) return
  const payload = {
    mode: 'deep' as const,
    question: question.value,
    result: {
      tendency: summary.value.tendency,
      reasons: summary.value.reasons,
      uncertainties: summary.value.uncertainties,
      nextSteps: summary.value.nextSteps,
      stagedPlan: summary.value.stagedPlan,
    },
  }

  // 内容变化时更换幂等键；网络失败重试沿用原键，避免重复保存
  const signature = JSON.stringify(payload)
  if (!decisionKey || decisionKeySignature !== signature) {
    decisionKey = crypto.randomUUID()
    decisionKeySignature = signature
  }

  saving.value = true
  saveError.value = ''
  try {
    await createDecision(payload, decisionKey)
    saved.value = true
  } catch (err) {
    saveError.value = toErrorMessage(err)
  } finally {
    saving.value = false
  }
}

// ---- 加入我的行动：从总结的下一步中选一条，用户确认后才建待办 ----

/** 重置面板状态；幂等键一并丢弃，避免旧内容被复用 */
function resetActionPanel() {
  actionOpen.value = false
  actionStepIndex.value = 0
  actionTitle.value = ''
  actionNext.value = ''
  actionError.value = ''
  actionAdded.value = false
  actionKey = ''
  actionKeySignature = ''
}

function toggleActionPanel() {
  if (!summary.value || summary.value.nextSteps.length === 0) return
  if (actionOpen.value) {
    actionOpen.value = false
    return
  }
  actionOpen.value = true
  actionError.value = ''
  actionAdded.value = false
  selectActionStep(0)
}

/** 切换选中的下一步，同时把标题与下一步回填成可编辑的默认值 */
function selectActionStep(index: number) {
  const step = summary.value?.nextSteps[index] ?? ''
  actionStepIndex.value = index
  actionTitle.value = step
  actionNext.value = step
}

async function submitAction() {
  if (!summary.value || actionSubmitting.value || actionAdded.value) return
  const step = summary.value.nextSteps[actionStepIndex.value] ?? ''
  let draft: ReturnType<typeof buildDeepTodoDraft>
  try {
    draft = buildDeepTodoDraft({
      question: question.value,
      nextStep: step,
      edits: { title: actionTitle.value, nextAction: actionNext.value },
    })
  } catch (err) {
    actionError.value =
      err instanceof Error && err.message ? err.message : '请先选择一条下一步'
    return
  }

  // 内容变化时更换幂等键；网络失败重试沿用原键，避免重复创建
  const signature = JSON.stringify(draft)
  if (!actionKey || actionKeySignature !== signature) {
    actionKey = crypto.randomUUID()
    actionKeySignature = signature
  }

  actionSubmitting.value = true
  actionError.value = ''
  try {
    await createTodo(draft, actionKey)
    actionAdded.value = true
  } catch (err) {
    actionError.value = toErrorMessage(err)
  } finally {
    actionSubmitting.value = false
  }
}

function endConversation() {
  router.push({ name: 'home' })
}

/** 路由 query.q → 页面状态；忽略带草稿的等待状态 */
function syncFromQuery() {
  const raw = route.query.q
  const text = typeof raw === 'string' ? raw.trim() : ''
  question.value = text
  resetConversation()
  if (!text) {
    status.value = 'empty'
    return
  }
  void loadOpening()
}

// ---- 草稿恢复与保存 ----

/** 从已读草稿恢复页面状态 */
function resumeConversation() {
  const d = resumeDraft.value
  if (!d) return
  conversationToken += 1
  abortActiveStream()
  streamingMessageId = null
  question.value = d.question

  // 异常兜底：空消息草稿不能当作历史对话，按有效问题重新开场
  if (d.messages.length === 0) {
    resumeDraft.value = null
    showResumeDialog.value = false
    resetConversation()
    draft.value = d.draftInput
    if (!question.value.trim()) {
      status.value = 'empty'
      return
    }
    void loadOpening()
    return
  }

  messages.value = d.messages
  canSummarize.value = d.canSummarize
  summary.value = d.summary
  saved.value = d.saved
  draft.value = d.draftInput
  assistantWaiting.value = false
  sendError.value = ''
  errorMessage.value = ''
  summaryError.value = ''
  saving.value = false
  saveError.value = ''
  decisionKey = ''
  decisionKeySignature = ''
  status.value = d.messages.length > 0 ? 'ready' : 'empty'
  resumeDraft.value = null
  showResumeDialog.value = false
  void nextTick(scrollToBottom)
}

/** 放弃旧草稿，按当前路由 q 正常开始 */
function startFreshConversation() {
  clearCurrentDraft()
  resumeDraft.value = null
  showResumeDialog.value = false
  syncFromQuery()
}

/** 用户主动点「新建对话」——清草稿 + 回空状态 */
function startNewConversation() {
  clearCurrentDraft()
  abortActiveStream()
  streamingMessageId = null
  resumeDraft.value = null
  showResumeDialog.value = false
  conversationToken += 1
  messages.value = []
  draft.value = ''
  assistantWaiting.value = false
  sendError.value = ''
  errorMessage.value = ''
  canSummarize.value = false
  summary.value = null
  summaryLoading.value = false
  summaryError.value = ''
  saved.value = false
  saving.value = false
  saveError.value = ''
  decisionKey = ''
  decisionKeySignature = ''
  question.value = ''
  status.value = 'empty'
  router.replace({ name: 'deep' })
}

/** 300ms 防抖写入 localStorage */
let saveTimer: number | null = null
function scheduleSave() {
  if (saveTimer !== null) window.clearTimeout(saveTimer)
  saveTimer = window.setTimeout(() => {
    saveTimer = null
    const q = question.value.trim()
    // 没有实际消息时不写草稿：避免生成空对话草稿，也避免覆盖别的问题的旧草稿
    if (!q || messages.value.length === 0) return
    saveDraft({
      question: q,
      messages: messages.value,
      canSummarize: canSummarize.value,
      summary: summary.value,
      saved: saved.value,
      draftInput: draft.value,
      updatedAt: Date.now(),
    }, draftOwnerId)
  }, 300)
}

watch(
  [question, messages, canSummarize, summary, saved, draft],
  () => {
    // 不要在恢复草稿或等待用户选择时触发写入——
    // 否则恢复过程本身就会覆盖原始草稿
    if (showResumeDialog.value) return
    scheduleSave()
  },
  { deep: true },
)

onBeforeUnmount(() => {
  // 离开页面时中断流式请求，并丢弃未完成的半截助手消息，避免写入草稿
  const partialId = streamingMessageId
  abortActiveStream()
  streamingMessageId = null
  if (partialId) {
    messages.value = messages.value.filter((message) => message.id !== partialId)
  }
  if (saveTimer !== null) {
    window.clearTimeout(saveTimer)
    saveTimer = null
  }
  const q = question.value.trim()
  if (!q || messages.value.length === 0) return
  saveDraft({
    question: q,
    messages: messages.value,
    canSummarize: canSummarize.value,
    summary: summary.value,
    saved: saved.value,
    draftInput: draft.value,
    updatedAt: Date.now(),
  }, draftOwnerId)
})

/** 初始化：先检查本地是否有未完成的草稿 */
function checkDraftOnEnter() {
  const raw = route.query.q
  const text = typeof raw === 'string' ? raw.trim() : ''
  const saved = loadDraft(draftOwnerId)

  // 只有“含实际消息、且属于当前问题（或当前没有问题）”的草稿才提示恢复；
  // 空草稿和别的问题的草稿都不弹窗，也不删除，避免误恢复或误删。
  const canResume =
    saved !== null &&
    saved.messages.length > 0 &&
    (text === '' || isDraftFor(text, draftOwnerId))

  if (canResume && !assistantWaiting.value && !summaryLoading.value) {
    // 有完整草稿且当前不在进行任何异步操作 → 提示恢复
    resumeDraft.value = saved
    showResumeDialog.value = true
    // 同时用草稿里的问题作为页面 question，便于弹窗里展示
    question.value = saved.question
    return
  }

  // 无可恢复草稿 → 按当前问题正常开始；旧草稿保留在本地，不做删除
  question.value = text
  resetConversation()
  if (!text) {
    status.value = 'empty'
    return
  }
  void loadOpening()
}

checkDraftOnEnter()

watch(
  () => route.query.q,
  () => {
    // 等待恢复选择时忽略路由变化；草稿恢复后 watch 正常接管
    if (showResumeDialog.value) return
    syncFromQuery()
  },
)

function goHome() {
  router.push({ name: 'home' })
}
</script>

<template>
  <div class="deep">
    <LeafSprig class="deep__leaf" />
    <!-- 空状态：直接访问 /deep，无 q 参数 -->
    <template v-if="status === 'empty'">
      <EmptyState
        title="慢慢聊，不急着有答案"
        description="从首页写下你正在纠结的选择，再选择“深度思考”。这里会陪你一轮一轮梳理目标、顾虑和可选方案，最后怎么决定仍然由你。"
      >
        <BaseButton variant="primary" @click="goHome">回到首页开始</BaseButton>
      </EmptyState>
    </template>

    <!-- 开场加载中 -->
    <template v-else-if="status === 'loading'">
      <section class="loading-wrap">
        <LoadingState text="正在理解你的问题…" />
      </section>
    </template>

    <!-- 开场失败 -->
    <template v-else-if="status === 'error'">
      <ErrorState
        title="对话没有开始成功"
        :description="errorMessage"
        retry-text="重新开始"
        @retry="loadOpening"
      />
    </template>

    <!-- 对话 -->
    <template v-else>
      <section class="talk">
        <header class="talk__header">
          <div class="talk__heading">
            <h1 class="talk__title">陪我想清楚</h1>
            <p class="talk__subtitle">重要的人生选择，一轮一轮梳理，不急着马上有答案。</p>
          </div>
          <div class="talk__header-actions">
            <BaseButton variant="text" @click="startNewConversation">新建对话</BaseButton>
          </div>
        </header>

        <p class="talk__question">
          正在聊：<span class="talk__question-text">{{ question }}</span>
        </p>

        <BaseCard class="talk__card">
          <div
            ref="timelineRef"
            class="timeline"
            role="log"
            aria-live="polite"
            aria-relevant="additions"
            aria-label="对话记录"
          >
            <!-- 空内容的助手占位消息（流式尚未出字）不渲染气泡，避免与「正在整理…」重复；
                 数据仍保留在 messages 中，首个 delta 到达后正常显示并逐步增长。 -->
            <template v-for="message in messages" :key="message.id">
              <div
                v-if="message.role !== 'assistant' || message.content"
                class="msg"
                :class="`msg--${message.role}`"
              >
                <div class="msg__meta">
                  <span class="msg__who">{{ message.role === 'assistant' ? '拾念' : '你' }}</span>
                  <span v-if="message.role === 'assistant'" class="msg__round">
                    第 {{ message.round }} 轮
                  </span>
                </div>
                <div class="msg__bubble">
                  <p class="msg__text">{{ message.content }}</p>
                </div>
              </div>
            </template>

            <div
              v-if="assistantWaiting && !messages[messages.length - 1]?.content"
              class="msg msg--assistant"
            >
              <div class="msg__meta">
                <span class="msg__who">拾念</span>
              </div>
              <div class="msg__bubble msg__bubble--typing" role="status">
                <span class="typing-dot"></span>
                <span class="typing-dot"></span>
                <span class="typing-dot"></span>
                <span class="typing-text">正在整理…</span>
              </div>
            </div>

            <div v-if="sendError" class="send-error" role="alert">
              <p class="send-error__text">{{ sendError }}</p>
              <BaseButton variant="text" @click="requestReply">重试这一轮</BaseButton>
            </div>
          </div>

          <!-- 阶段性总结：信息足够后由用户主动生成 -->
          <section
            v-if="canSummarize || summary || summaryError"
            ref="summarySectionRef"
            class="summary"
          >
            <div class="summary__head">
              <div class="summary__intro">
                <p class="section__eyebrow">阶段性总结</p>
                <p v-if="!summary" class="summary__hint">
                  已经聊了几轮，可以先看看目前的阶段性结论，也可以继续聊。
                </p>
              </div>
              <BaseButton
                v-if="!summary"
                variant="secondary"
                :disabled="summaryLoading"
                @click="generateSummary"
              >
                {{ summaryLoading ? '正在整理…' : '生成阶段性总结' }}
              </BaseButton>
            </div>

            <p v-if="summaryError" class="summary__error" role="alert">
              {{ summaryError }}
              <BaseButton variant="text" @click="generateSummary">重试</BaseButton>
            </p>

            <div v-if="summary" class="summary__panel">
              <div class="summary__block">
                <p class="summary__label">目前的倾向</p>
                <p class="summary__tendency">{{ summary.tendency }}</p>
              </div>

              <div class="summary__grid">
                <div class="summary__block">
                  <p class="summary__label">理由</p>
                  <ul class="summary__list">
                    <li v-for="item in summary.reasons" :key="item">{{ item }}</li>
                  </ul>
                </div>
                <div class="summary__block">
                  <p class="summary__label">仍然不确定的地方</p>
                  <ul class="summary__list">
                    <li v-for="item in summary.uncertainties" :key="item">{{ item }}</li>
                  </ul>
                </div>
              </div>

              <div class="summary__block">
                <p class="summary__label">下一步可以做的事</p>
                <ul class="summary__list">
                  <li v-for="item in summary.nextSteps" :key="item">{{ item }}</li>
                </ul>
              </div>

              <div v-if="summary.stagedPlan" class="summary__staged">
                <p class="summary__label">如果暂时不想定下来</p>
                <p class="summary__staged-text">{{ summary.stagedPlan }}</p>
              </div>

              <div class="summary__actions">
                <BaseButton variant="secondary" @click="continueTalking">继续讨论</BaseButton>
                <BaseButton
                  variant="primary"
                  :disabled="saving || saved"
                  @click="saveDecision"
                >
                  {{ saving ? '保存中…' : saved ? '已保存' : '保存这次决定' }}
                </BaseButton>
                <BaseButton
                  variant="secondary"
                  :disabled="
                    summary.nextSteps.length === 0 || actionSubmitting || actionAdded
                  "
                  @click="toggleActionPanel"
                >
                  {{ actionAdded ? '已加入我的行动' : '加入我的行动' }}
                </BaseButton>
                <BaseButton variant="text" @click="endConversation">结束并回首页</BaseButton>
              </div>

              <p v-if="summary.nextSteps.length === 0" class="summary__note">
                这次总结没有可执行的下一步，暂时无法加入我的行动。
              </p>

              <div v-if="actionOpen" class="action-panel">
                <p class="action-panel__hint">
                  选一条下一步，确认后才会加入「我的行动」；不会自动创建待办。
                </p>
                <ul class="action-panel__choices">
                  <li v-for="(item, index) in summary.nextSteps" :key="item">
                    <label
                      class="action-choice"
                      :class="{ 'action-choice--active': actionStepIndex === index }"
                    >
                      <input
                        type="radio"
                        name="deep-next-step"
                        :checked="actionStepIndex === index"
                        @change="selectActionStep(index)"
                      />
                      <span class="action-choice__text">{{ item }}</span>
                    </label>
                  </li>
                </ul>
                <div class="action-panel__fields">
                  <BaseInput
                    v-model="actionTitle"
                    label="行动标题"
                    placeholder="给这个行动起一个短标题"
                    :disabled="actionSubmitting"
                  />
                  <BaseTextarea
                    v-model="actionNext"
                    label="下一步要做什么"
                    :rows="2"
                    :maxlength="200"
                    :disabled="actionSubmitting"
                  />
                  <p class="action-panel__goal">目标：{{ question }}</p>
                </div>
                <p v-if="actionError" class="summary__error" role="alert">
                  {{ actionError }}
                </p>
                <p v-if="actionAdded" class="summary__saved" role="status">
                  已加入「我的行动」，可以在那里补充进展。
                </p>
                <div class="summary__actions">
                  <BaseButton
                    variant="secondary"
                    :disabled="actionSubmitting"
                    @click="toggleActionPanel"
                  >
                    取消
                  </BaseButton>
                  <BaseButton
                    variant="primary"
                    :disabled="actionSubmitting || actionAdded"
                    @click="submitAction"
                  >
                    {{ actionSubmitting ? '正在加入…' : actionAdded ? '已加入我的行动' : '确认加入' }}
                  </BaseButton>
                </div>
              </div>

              <p v-if="saveError" class="summary__error" role="alert">{{ saveError }}</p>
              <p v-if="saved" class="summary__saved" role="status">
                已保存这次决定。
              </p>
              <p class="summary__note">总结只是阶段性视角，最终怎么决定仍然由你。</p>
            </div>
          </section>

          <div ref="composerRef" class="composer" @keydown="onKeydown">
            <BaseTextarea
              v-model="draft"
              label="继续说说你的想法"
              placeholder="可以直接回答上面的问题，也可以补充新的顾虑或条件..."
              :rows="3"
              :maxlength="500"
              hint="按 Ctrl / ⌘ + Enter 也可以发送"
              :disabled="assistantWaiting"
            />
            <div class="composer__actions">
              <p class="composer__note">对话与总结为演示内容，保存后会记录这次决定。</p>
              <BaseButton variant="primary" :disabled="!canSend" @click="send">发送</BaseButton>
            </div>
          </div>
        </BaseCard>
      </section>
    </template>

    <!-- 恢复旧草稿提示（方案 A） -->
    <ConfirmDialog
      :model-value="showResumeDialog"
      title="上次的对话还没聊完"
      :message="resumeDraft?.question ? `上次在聊：「${resumeDraft.question}」，现在要继续吗？` : '上次的对话还没聊完，现在要继续吗？'"
      confirm-text="继续上次对话"
      cancel-text="开始新对话"
      @confirm="resumeConversation"
      @cancel="startFreshConversation"
    />
  </div>
</template>

<style scoped>
.deep {
  position: relative;
  display: grid;
  gap: var(--space-8);
  align-content: start;
}

/* 页头叶片：落在页面顶部留白，避开右上角徽标与对话区 */
.deep__leaf {
  position: absolute;
  top: calc(-1 * var(--space-12));
  right: 0;
  opacity: 0.8;
}

.loading-wrap {
  padding: var(--space-12) 0;
  display: grid;
  justify-items: center;
}

.talk {
  display: grid;
  gap: var(--space-4);
}

.talk__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.talk__header-actions {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-shrink: 0;
}

.talk__heading {
  display: grid;
  gap: var(--space-2);
}

.talk__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  color: var(--color-primary);
}

.talk__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.talk__question {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.talk__question-text {
  color: var(--color-primary);
  font-style: italic;
}

/* 对话区：固定高度内滚动 */
.timeline {
  display: grid;
  gap: var(--space-5);
  max-height: min(56vh, 520px);
  padding-right: var(--space-2);
  overflow-y: auto;
  overscroll-behavior: contain;
}

.msg {
  display: grid;
  gap: var(--space-1);
  max-width: 78%;
}

.msg--assistant {
  justify-self: start;
}

.msg--user {
  justify-self: end;
}

.msg__meta {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.msg--user .msg__meta {
  justify-content: flex-end;
}

.msg__who {
  color: var(--color-text);
}

.msg__round {
  color: var(--color-text-muted);
}

.msg__bubble {
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background-color: var(--color-bg);
}

.msg--user .msg__bubble {
  border-color: transparent;
  background-color: var(--color-primary);
  color: var(--color-nav-text);
}

.msg__text {
  margin: 0;
  font-size: var(--text-body);
  line-height: var(--leading-body);
  white-space: pre-line;
  overflow-wrap: anywhere;
}

/* 等待回复 */
.msg__bubble--typing {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.typing-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background-color: var(--color-accent);
  animation: typing-bounce 1.2s ease-in-out infinite;
}

.typing-dot:nth-child(2) {
  animation-delay: 0.15s;
}

.typing-dot:nth-child(3) {
  animation-delay: 0.3s;
}

.typing-text {
  margin-left: var(--space-1);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

@keyframes typing-bounce {
  0%,
  60%,
  100% {
    transform: translateY(0);
    opacity: 0.45;
  }

  30% {
    transform: translateY(-4px);
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .typing-dot {
    animation: none;
  }
}

/* 发送失败 */
.send-error {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-terracotta);
  border-radius: var(--radius-input);
  background-color: var(--color-surface);
}

.send-error__text {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-terracotta-text);
}

/* 阶段性总结 */
.section__eyebrow {
  margin: 0;
  font-size: var(--text-caption);
  letter-spacing: 1px;
  color: var(--color-text-muted);
}

.summary {
  display: grid;
  gap: var(--space-4);
  margin-top: var(--space-6);
  padding-top: var(--space-4);
  border-top: 1px dashed var(--color-border);
}

.summary__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.summary__intro {
  display: grid;
  gap: var(--space-2);
}

.summary__hint {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.summary__error {
  margin: 0;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--text-ui);
  color: var(--color-terracotta-text);
}

.summary__panel {
  display: grid;
  gap: var(--space-4);
  padding: var(--space-4) var(--space-6);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background-color: var(--color-bg);
}

.summary__block {
  display: grid;
  gap: var(--space-2);
}

.summary__label {
  margin: 0;
  font-size: var(--text-caption);
  letter-spacing: 1px;
  color: var(--color-text-muted);
}

.summary__tendency {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.summary__grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-4);
}

.summary__list {
  margin: 0;
  padding-left: var(--space-4);
  display: grid;
  gap: var(--space-1);
  font-size: var(--text-ui);
  color: var(--color-text);
  line-height: var(--leading-body);
}

.summary__list li {
  list-style: disc;
}

.summary__staged {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
}

.summary__staged-text {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-primary);
  line-height: var(--leading-body);
}

.summary__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-3);
  padding-top: var(--space-4);
  border-top: 1px dashed var(--color-border);
}

.summary__saved {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-primary);
  line-height: var(--leading-body);
}

.summary__note {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

/* 加入我的行动：下一步选择与可编辑字段 */
.action-panel {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px dashed var(--color-border);
  border-radius: var(--radius-card);
  background-color: var(--color-surface);
}

.action-panel__hint {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.action-panel__choices {
  display: grid;
  gap: var(--space-2);
  margin: 0;
  padding: 0;
  list-style: none;
}

.action-choice {
  display: flex;
  align-items: flex-start;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-input);
  cursor: pointer;
}

.action-choice--active {
  border-color: var(--color-accent);
}

.action-choice__text {
  font-size: var(--text-ui);
  line-height: var(--leading-body);
}

.action-panel__fields {
  display: grid;
  gap: var(--space-3);
}

.action-panel__goal {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

/* 输入区 */
.composer {
  display: grid;
  gap: var(--space-3);
  margin-top: var(--space-6);
  padding-top: var(--space-5);
  border-top: 1px dashed var(--color-border);
}

.composer__actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-4);
}

.composer__note {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

@media (max-width: 860px) {
  .talk__header {
    flex-direction: column;
  }

  .msg {
    max-width: 92%;
  }

  .summary__head {
    flex-direction: column;
  }

  .summary__grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .composer__actions {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
