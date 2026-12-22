<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import BaseInput from '../components/base/BaseInput.vue'
import BaseTextarea from '../components/base/BaseTextarea.vue'
import EmptyState from '../components/base/EmptyState.vue'
import ErrorState from '../components/base/ErrorState.vue'
import LeafSprig from '../components/decor/LeafSprig.vue'
import { fetchImpulseReviewStream } from '../api/impulseStream'
import type { ImpulseStreamEvent } from '../api/impulseStream'
import { toErrorMessage } from '../api/http'
import { useTodoStore } from '../composables/useTodoStore'
import {
  buildImpulseTodoDraft,
  toCreateTodoBody,
  type ImpulseTodoDraft,
} from '../data/impulseTodoDraft'
import type { ImpulseInterceptionResult } from '../types/impulseInterception'

type PageStatus = 'empty' | 'loading' | 'ready' | 'error' | 'cancelled'

const route = useRoute()
const router = useRouter()

/** 路由 query.q 的原始问题 */
const question = ref('')
/** 页面主状态 */
const status = ref<PageStatus>('empty')
/** AI 分析结果，ready 时才有值 */
const result = ref<ImpulseInterceptionResult | null>(null)
/** 错误信息，error 时展示 */
const errorMessage = ref('')
/** 澄清分支里用户补充的内容 */
const supplement = ref('')

/** 成本默认只展示前 3 项，其余按需展开 */
const costsExpanded = ref(false)
/** 展示层限制：动机最多 3 条，替代方案最多 2 条 */
const displayMotives = computed(() => result.value?.motives.slice(0, 3) ?? [])
const displayAlternatives = computed(() => result.value?.alternatives.slice(0, 2) ?? [])
const displayCosts = computed(() => {
  const costs = result.value?.costs ?? []
  return costsExpanded.value ? costs : costs.slice(0, 3)
})
const hiddenCostCount = computed(() => Math.max((result.value?.costs.length ?? 0) - 3, 0))

// ---- 陪伴式加载：固定前端文案，不提交给 AI，也不持久化 ----
const WAITING_QUESTIONS = [
  {
    question: '如果今天不做这个决定，我会失去什么？',
    hint: '试着区分「真实的损失」和「暂时没有得到的满足」。',
  },
  {
    question: '我真正想解决的问题是什么？',
    hint: '把想要的东西先放一边，描述它背后让你不舒服的那件事。',
  },
  {
    question: '一周以后，我还会觉得这个决定值得吗？',
    hint: '想象一周后普通的一天，这个决定还在发挥什么作用。',
  },
  {
    question: '有没有一种成本更低的尝试方式？',
    hint: '先找一个范围小、可撤回、花费少的版本。',
  },
  {
    question: '我是因为真正需要，还是因为此刻特别想要？',
    hint: '不急着评判自己，只看看这种渴望出现时，你正在经历什么。',
  },
]
const LOADING_SUBTITLES = [
  '正在梳理这次决定……',
  '正在分析可能的成本……',
  '正在寻找更合适的选择……',
  '再给我一点时间，我们认真想一想。',
]
const loadingQuestionIndex = ref(0)
const loadingHintVisible = ref(false)
const loadingPhase = ref(0)
const currentWaitingQuestion = computed(() => WAITING_QUESTIONS[loadingQuestionIndex.value])
const loadingSubtitle = computed(() => LOADING_SUBTITLES[loadingPhase.value])
const loadingNote = computed(() => {
  if (loadingPhase.value >= 3) return '你可以先想一想上面的问题，不用着急。'
  if (loadingPhase.value >= 2) return '复杂的决定，值得多一点耐心。'
  return ''
})
let nextWaitingQuestionIndex = 0
const loadingTimers: number[] = []

function stopLoadingExperience() {
  for (const timer of loadingTimers) window.clearTimeout(timer)
  loadingTimers.length = 0
}

function startLoadingExperience() {
  stopLoadingExperience()
  loadingQuestionIndex.value = nextWaitingQuestionIndex
  nextWaitingQuestionIndex = (nextWaitingQuestionIndex + 1) % WAITING_QUESTIONS.length
  loadingHintVisible.value = false
  loadingPhase.value = 0
  loadingTimers.push(
    window.setTimeout(() => {
      loadingPhase.value = 1
    }, 15000),
    window.setTimeout(() => {
      loadingPhase.value = 2
    }, 35000),
    window.setTimeout(() => {
      loadingPhase.value = 3
    }, 60000),
  )
}

function showNextWaitingQuestion() {
  loadingQuestionIndex.value = (loadingQuestionIndex.value + 1) % WAITING_QUESTIONS.length
  loadingHintVisible.value = false
}

function toggleWaitingHint() {
  loadingHintVisible.value = !loadingHintVisible.value
}

// ---- 流式生成状态：只做预览，最终结果仍以接口返回的完整对象为准 ----

type StreamMode = 'pending' | 'analysis' | 'clarification'

interface StreamPreviewCard {
  key: string
  title: string
  text: string
  meta?: string
}

/** 已完成分节的预览卡片；顺序与后端分节完成顺序一致 */
const streamCards = ref<StreamPreviewCard[]>([])
/** 当前模式；澄清模式下不展示任何正式分析分节 */
const streamMode = ref<StreamMode>('pending')
/** 正在生成的分节标题与临时文本 */
const activeSectionLabel = ref('')
const activeSectionText = ref('')

const hasStreamContent = computed(
  () => streamCards.value.length > 0 || activeSectionLabel.value !== '',
)
const streamStatusText = computed(() =>
  streamMode.value === 'clarification'
    ? '这次分析需要你先补充一点信息，正在整理要问的问题……'
    : '先停一下，正在把动机、代价和替代做法逐段理清。',
)

let activeSectionKey = ''
let activeField: string | null | undefined

const SECTION_LABELS: Record<string, string> = {
  acknowledgement: '先停一下',
  motive_summary: '整体动机',
  motives: '可能的动机',
  costs: '需要付出的代价',
  alternatives: '更低成本的替代方案',
  unknowns: '还需要确认的信息',
  cooling_period: '冷静期建议',
}

function sectionKey(section: string, index: number | null): string {
  return `${section}:${index ?? 'single'}`
}

function sectionLabel(section: string, index: number | null): string {
  const base = SECTION_LABELS[section] ?? '正在整理'
  return index === null ? base : `${base} ${index + 1}`
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null ? (value as Record<string, unknown>) : {}
}

function asText(value: unknown): string {
  return typeof value === 'string' ? value : ''
}

function buildPreviewCard(
  section: string,
  index: number | null,
  data: unknown,
): StreamPreviewCard | null {
  const key = sectionKey(section, index)
  switch (section) {
    case 'acknowledgement':
    case 'motive_summary':
    case 'unknowns':
      return { key, title: sectionLabel(section, index), text: asText(data) }
    case 'motives': {
      const item = asRecord(data)
      return {
        key,
        title: sectionLabel(section, index),
        text: asText(item.statement),
        meta: item.basis ? `依据：${asText(item.basis)}` : undefined,
      }
    }
    case 'costs': {
      const item = asRecord(data)
      const known = item.status === 'known'
      return {
        key,
        title: asText(item.label) || sectionLabel(section, index),
        text: known ? asText(item.detail) : `需要核对：${asText(item.to_verify)}`,
        meta: known ? '已明确' : '尚待核实',
      }
    }
    case 'alternatives': {
      const item = asRecord(data)
      return {
        key,
        title: asText(item.title) || sectionLabel(section, index),
        text: asText(item.description),
        meta: item.validation_signal ? `验证信号：${asText(item.validation_signal)}` : undefined,
      }
    }
    case 'cooling_period': {
      const item = asRecord(data)
      const days = typeof item.suggested_days === 'number' ? item.suggested_days : 0
      return {
        key,
        title: sectionLabel(section, index),
        text: `建议 ${days} 天`,
        meta: asText(item.rationale) || undefined,
      }
    }
    default:
      return null
  }
}

function upsertPreviewCard(card: StreamPreviewCard) {
  const index = streamCards.value.findIndex((item) => item.key === card.key)
  const next = [...streamCards.value]
  if (index >= 0) next[index] = card
  else next.push(card)
  streamCards.value = next
}

function clearActiveSection() {
  activeSectionLabel.value = ''
  activeSectionText.value = ''
  activeSectionKey = ''
  activeField = undefined
}

function resetStreamState() {
  streamCards.value = []
  streamMode.value = 'pending'
  clearActiveSection()
}

function handleStreamEvent(event: ImpulseStreamEvent) {
  switch (event.type) {
    case 'mode':
      streamMode.value = event.needs_clarification ? 'clarification' : 'analysis'
      return
    case 'clarification_required':
      streamMode.value = 'clarification'
      clearActiveSection()
      return
    case 'analysis_ready':
      // 中间就绪信号：不改变页面状态，最终完成仍等接口返回完整结果
      return
    case 'section_start':
      if (streamMode.value === 'clarification') return
      activeSectionKey = sectionKey(event.section, event.index)
      activeField = undefined
      activeSectionText.value = ''
      activeSectionLabel.value = sectionLabel(event.section, event.index)
      return
    case 'section_delta': {
      if (streamMode.value === 'clarification') return
      if (sectionKey(event.section, event.index) !== activeSectionKey) {
        activeSectionKey = sectionKey(event.section, event.index)
        activeField = undefined
        activeSectionText.value = ''
        activeSectionLabel.value = sectionLabel(event.section, event.index)
      }
      const field = event.field ?? null
      if (activeField !== undefined && field !== activeField && activeSectionText.value) {
        activeSectionText.value += '\n'
      }
      activeField = field
      activeSectionText.value += event.delta
      scheduleFollowScroll()
      return
    }
    case 'section_complete': {
      if (streamMode.value === 'clarification') return
      const card = buildPreviewCard(event.section, event.index, event.data)
      if (card) upsertPreviewCard(card)
      if (sectionKey(event.section, event.index) === activeSectionKey) clearActiveSection()
      scheduleFollowScroll()
      return
    }
  }
}

// ---- 滚动跟随：仅在用户原本接近页面底部时跟随新内容 ----

const FOLLOW_SCROLL_THRESHOLD = 120
let followStream = true
let followScheduled = false

function prefersReducedMotion(): boolean {
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches
}

function isNearBottom(): boolean {
  const doc = document.documentElement
  const remaining = doc.scrollHeight - (window.scrollY + window.innerHeight)
  return remaining <= FOLLOW_SCROLL_THRESHOLD
}

function updateFollowState() {
  followStream = isNearBottom()
}

function scheduleFollowScroll() {
  if (!followStream || followScheduled) return
  followScheduled = true
  void nextTick(() => {
    followScheduled = false
    if (!followStream) return
    window.scrollTo({
      top: document.documentElement.scrollHeight,
      behavior: prefersReducedMotion() ? 'auto' : 'smooth',
    })
  })
}

// ---- 请求控制：序号 + AbortController，旧请求不得覆盖新状态 ----

/**
 * 请求序号：同页面内快速切换问题时，只接受最新一次结果，
 * 避免旧请求覆盖新状态。
 */
let requestSeq = 0
let activeController: AbortController | null = null
let disposed = false

function cancelActiveRequest() {
  const controller = activeController
  if (!controller) return
  activeController = null
  controller.abort()
}

function isAbortError(error: unknown): boolean {
  return (
    typeof error === 'object' &&
    error !== null &&
    (error as { name?: unknown }).name === 'AbortError'
  )
}

/** 用户主动停止：取消请求并进入中性的已停止状态，不展示失败提示 */
function cancelGeneration() {
  requestSeq += 1
  cancelActiveRequest()
  stopLoadingExperience()
  resetStreamState()
  result.value = null
  errorMessage.value = ''
  status.value = 'cancelled'
}

async function runWith(questionText: string, supplementText = '') {
  const seq = ++requestSeq
  cancelActiveRequest()
  const controller = new AbortController()
  activeController = controller

  status.value = 'loading'
  result.value = null
  errorMessage.value = ''
  costsExpanded.value = false
  resetStreamState()
  followStream = isNearBottom()
  startLoadingExperience()

  try {
    const data = await fetchImpulseReviewStream(
      { question: questionText, supplement: supplementText || undefined },
      {
        signal: controller.signal,
        onEvent: (event) => {
          if (seq !== requestSeq) return
          handleStreamEvent(event)
        },
      },
    )
    if (seq !== requestSeq) return
    stopLoadingExperience()
    result.value = data
    status.value = 'ready'
    resetStreamState()
  } catch (error) {
    if (seq !== requestSeq || disposed) return
    stopLoadingExperience()
    if (isAbortError(error)) {
      resetStreamState()
      status.value = 'cancelled'
      return
    }
    errorMessage.value = toErrorMessage(error)
    status.value = 'error'
  } finally {
    if (activeController === controller) activeController = null
  }
}

onMounted(() => {
  window.addEventListener('scroll', updateFollowState, { passive: true })
})

onUnmounted(() => {
  disposed = true
  stopLoadingExperience()
  cancelActiveRequest()
  window.removeEventListener('scroll', updateFollowState)
})

/** 路由 query.q → 页面状态 */
function syncFromQuery() {
  stopLoadingExperience()
  const raw = route.query.q
  const text = typeof raw === 'string' ? raw.trim() : ''
  question.value = text
  // 换了新问题，上一轮的补充输入和操作状态都不再适用
  supplement.value = ''
  costsExpanded.value = false
  resetActionState()
  resetStreamState()
  if (!text) {
    requestSeq += 1
    cancelActiveRequest()
    status.value = 'empty'
    result.value = null
    errorMessage.value = ''
    return
  }
  void runWith(text)
}

// ---- 四种自主操作（用户确认后创建真实待办）----

type ActionKind = 'adopt' | 'modify' | 'cooling' | 'proceed'

interface ActionSubmitState {
  kind: ActionKind
  status: 'submitting' | 'done' | 'failed'
  /** 已创建或正在创建的待办标题；构建失败时为空 */
  title: string
  /** 失败原因；提交中与成功时为空 */
  message: string
}

const todoStore = useTodoStore()

/** 当前展开的操作；null 表示回收到四个入口 */
const activeAction = ref<ActionKind | null>(null)
/** 确认后的提交状态：提交中 / 已加入 / 失败可重试 */
const actionSubmit = ref<ActionSubmitState | null>(null)
/** 最近一次提交的待办内容，失败重试时沿用同一幂等键 */
const pendingDraft = ref<ImpulseTodoDraft | null>(null)
const submitting = computed(() => actionSubmit.value?.status === 'submitting')
const submitEyebrow = computed(() => {
  const state = actionSubmit.value?.status
  if (state === 'done') return '已加入我的行动'
  if (state === 'failed') return '没有加入成功'
  if (state === 'submitting') return '正在加入我的行动'
  return ''
})

/** 同一份待办内容沿用同一个幂等键；内容变化时才重新生成 */
let todoKey = ''
let todoKeySignature = ''

// 采纳替代方案
const chosenAlternativeId = ref('')

// 修改方案
/** 修改的起点：已有方案 id，或 'custom' 表示从零创建 */
const modifyBaseId = ref('custom')
const editTitle = ref('')
const editDescription = ref('')
const modifyError = ref('')

// 设置冷静期
const coolingDaysInput = ref('')
const coolingDaysError = ref('')

// 仍决定执行
const proceedNote = ref('')

function resetActionState() {
  activeAction.value = null
  actionSubmit.value = null
  pendingDraft.value = null
  todoKey = ''
  todoKeySignature = ''
  chosenAlternativeId.value = ''
  modifyBaseId.value = 'custom'
  editTitle.value = ''
  editDescription.value = ''
  modifyError.value = ''
  coolingDaysInput.value = ''
  coolingDaysError.value = ''
  proceedNote.value = ''
}

/** 打开某个操作：同一时间只保留一个展开面板，并清掉上一条提交结果 */
function openAction(kind: ActionKind) {
  activeAction.value = kind
  actionSubmit.value = null
  pendingDraft.value = null
  modifyError.value = ''
  coolingDaysError.value = ''
  if (kind === 'adopt') {
    chosenAlternativeId.value = ''
  }
  if (kind === 'modify') {
    // 默认从空白方案开始；用户也可以选一条现有方案作为基础
    modifyBaseId.value = 'custom'
    editTitle.value = ''
    editDescription.value = ''
    }
  if (kind === 'cooling' && result.value) {
    coolingDaysInput.value = String(result.value.coolingPeriod.suggestedDays)
  }
  if (kind === 'proceed') {
    proceedNote.value = ''
  }
}

/** 收起面板，回到四个入口；已完成的分析与成功的提交结果保持不变 */
function cancelAction() {
  activeAction.value = null
  modifyError.value = ''
  coolingDaysError.value = ''
  if (actionSubmit.value && actionSubmit.value.status !== 'done') {
    actionSubmit.value = null
    pendingDraft.value = null
  }
}

/** 修改方案时，选中现有方案后用它的内容预填编辑区 */
function applyModifyBase() {
  if (!result.value) return
  if (modifyBaseId.value === 'custom') {
    editTitle.value = ''
    editDescription.value = ''
      return
  }
  const alternative = result.value.alternatives.find((a) => a.id === modifyBaseId.value)
  if (!alternative) return
  editTitle.value = alternative.title
  editDescription.value = alternative.description
}

const canConfirmAdopt = () => chosenAlternativeId.value.length > 0

/** 把「构建待办参数」与「提交」分开：构建失败不改页面主状态，只给可重试的失败卡片 */
function submitAction(kind: ActionKind, build: () => ImpulseTodoDraft) {
  let draft: ImpulseTodoDraft
  try {
    draft = build()
  } catch (error) {
    actionSubmit.value = {
      kind,
      status: 'failed',
      title: '',
      message: describeActionError(error),
    }
    return
  }
  void createFromDraft(kind, draft)
}

async function createFromDraft(kind: ActionKind, draft: ImpulseTodoDraft) {
  pendingDraft.value = draft
  const signature = JSON.stringify(toCreateTodoBody(draft))
  if (!todoKey || todoKeySignature !== signature) {
    todoKey = crypto.randomUUID()
    todoKeySignature = signature
  }
  actionSubmit.value = { kind, status: 'submitting', title: draft.title, message: '' }
  try {
    await todoStore.createTodo(
      {
        title: draft.title,
        goal: draft.goal,
        nextAction: draft.nextAction,
        dueDate: draft.dueDate,
        sourceType: draft.sourceType,
      },
      todoKey,
    )
    actionSubmit.value = { kind, status: 'done', title: draft.title, message: '' }
    activeAction.value = null
  } catch (error) {
    actionSubmit.value = {
      kind,
      status: 'failed',
      title: draft.title,
      message: describeActionError(error),
    }
  }
}

/** 失败重试：沿用同一份内容与幂等键，避免重复创建 */
function retrySubmit() {
  const draft = pendingDraft.value
  if (!draft) return
  void createFromDraft(actionSubmit.value?.kind ?? 'adopt', draft)
}

function dismissSubmit() {
  actionSubmit.value = null
  pendingDraft.value = null
}

function describeActionError(error: unknown): string {
  if (error instanceof Error && error.message) return error.message
  return toErrorMessage(error)
}

function confirmAdopt() {
  const current = result.value
  if (!current || !canConfirmAdopt()) return
  const index = current.alternatives.findIndex((item) => item.id === chosenAlternativeId.value)
  if (index < 0) return
  submitAction('adopt', () =>
    buildImpulseTodoDraft({
      action: 'adopt',
      result: current,
      question: question.value,
      alternativeIndex: index,
    }),
  )
}

function confirmModify() {
  const current = result.value
  const title = editTitle.value.trim()
  const description = editDescription.value.trim()
  if (!title || !description) {
    modifyError.value = '请先填写方案标题和说明，再确认。'
    return
  }
  if (!current) return
  submitAction('modify', () =>
    buildImpulseTodoDraft({
      action: 'modify',
      result: current,
      question: question.value,
      edits: { title, nextAction: description },
    }),
  )
}

function confirmCooling() {
  const current = result.value
  if (!current) return
  const raw = coolingDaysInput.value.trim()
  const days = Number(raw)
  if (!raw || !Number.isInteger(days) || days < 1 || days > 90) {
    coolingDaysError.value = '请填写 1 到 90 之间的整数天数。'
    return
  }
  coolingDaysError.value = ''
  submitAction('cooling', () =>
    buildImpulseTodoDraft({
      action: 'cooling',
      result: {
        ...current,
        coolingPeriod: { ...current.coolingPeriod, suggestedDays: days },
      },
      question: question.value,
    }),
  )
}

function confirmProceed() {
  const current = result.value
  if (!current) return
  const note = proceedNote.value.trim()
  // 备注随目标一起保存，避免用户写了却丢失
  const goal = note ? `${question.value}（备注：${note}）` : question.value
  submitAction('proceed', () =>
    buildImpulseTodoDraft({ action: 'proceed', result: current, question: goal }),
  )
}

function goActions() {
  router.push({ name: 'actions' })
}

// 首次进入 + 同页面内 query 变化
syncFromQuery()
watch(() => route.query.q, syncFromQuery)

/** 澄清分支：补充内容非空才允许重新生成 */
const canRegenerate = () => supplement.value.trim().length > 0

function regenerate() {
  if (!canRegenerate()) return
  void runWith(question.value, supplement.value.trim())
}

function retry() {
  if (question.value) void runWith(question.value, supplement.value.trim())
}

function goHome() {
  router.push({ name: 'home' })
}
</script>

<template>
  <div class="impulse">
    <LeafSprig class="impulse__leaf" />
    <!-- 空状态：直接访问 /impulse，无 q 参数 -->
    <template v-if="status === 'empty'">
      <EmptyState
        title="先停一下"
        description="从首页写下你正想立刻去做的事，再选择“冲动拦截”。这里会陪你一起看清动机、代价和替代做法，最后怎么做仍然由你决定。"
      >
        <BaseButton variant="primary" @click="goHome">回到首页开始</BaseButton>
      </EmptyState>
    </template>

    <!-- 加载中 -->
    <template v-else-if="status === 'loading'">
      <!-- 已开始输出：逐段展示预览，正式卡片只在对应分节完成后出现 -->
      <section v-if="hasStreamContent" class="stream" aria-busy="true" aria-labelledby="stream-title">
        <header class="stream__header">
          <h1 id="stream-title" class="stream__title">正在整理这次分析</h1>
          <p class="stream__subtitle" role="status" aria-live="polite">{{ streamStatusText }}</p>
        </header>

        <BaseCard v-for="card in streamCards" :key="card.key" class="stream-card">
          <template #header>
            <p class="section__eyebrow">{{ card.title }}</p>
          </template>
          <p class="stream-card__text">{{ card.text }}</p>
          <p v-if="card.meta" class="stream-card__meta">{{ card.meta }}</p>
        </BaseCard>

        <BaseCard v-if="activeSectionLabel" class="stream-card stream-card--active">
          <template #header>
            <p class="section__eyebrow">正在生成 · {{ activeSectionLabel }}</p>
          </template>
          <p class="stream-card__text stream-card__text--draft">{{ activeSectionText }}<span class="stream__ellipsis" aria-hidden="true">…</span></p>
        </BaseCard>

        <div class="stream__actions">
          <BaseButton variant="text" @click="cancelGeneration">停止生成</BaseButton>
        </div>
        <p class="stream__note">
          内容会一段一段出现；完整结果生成后，才会显示「由你决定下一步」的操作。
        </p>
      </section>

      <!-- 尚未有内容：陪伴式等待，不展示虚假进度或剩余时间 -->
      <section v-else class="waiting" aria-busy="true" aria-labelledby="waiting-title">
        <div class="waiting__visual" aria-hidden="true">
          <span class="waiting__halo"></span>
          <span class="waiting__core"></span>
          <span class="waiting__dot waiting__dot--one"></span>
          <span class="waiting__dot waiting__dot--two"></span>
          <span class="waiting__dot waiting__dot--three"></span>
        </div>

        <div class="waiting__heading">
          <h1 id="waiting-title" class="waiting__title">正在陪你想清楚这件事</h1>
          <p class="waiting__subtitle" role="status" aria-live="polite">{{ loadingSubtitle }}</p>
        </div>

        <BaseCard class="waiting-card">
          <template #header>
            <p class="section__eyebrow">等待的时候，也可以问自己</p>
          </template>
          <p :key="loadingQuestionIndex" class="waiting-card__question" aria-live="polite">
            {{ currentWaitingQuestion.question }}
          </p>
          <p v-if="loadingHintVisible" id="waiting-hint" class="waiting-card__hint">
            {{ currentWaitingQuestion.hint }}
          </p>
          <div class="waiting-card__actions">
            <BaseButton variant="text" @click="showNextWaitingQuestion">换一个问题</BaseButton>
            <BaseButton
              variant="text"
              :aria-expanded="loadingHintVisible"
              aria-controls="waiting-hint"
              @click="toggleWaitingHint"
            >
              {{ loadingHintVisible ? '收起提示' : '给我一点提示' }}
            </BaseButton>
          </div>
          <p class="waiting-card__note">
            不需要写下答案。问题和提示只用于当下思考，不会提交给 AI，也不会保存。
          </p>
        </BaseCard>

        <p class="waiting__note" aria-live="polite">{{ loadingNote }}</p>
        <BaseButton variant="text" @click="cancelGeneration">停止生成</BaseButton>
      </section>
    </template>

    <!-- 错误状态 -->
    <template v-else-if="status === 'error'">
      <ErrorState
        title="分析没有生成成功"
        :description="errorMessage"
        retry-text="重新生成"
        @retry="retry"
      />
    </template>

    <!-- 用户主动停止：不当作失败，也不保留未完成内容 -->
    <template v-else-if="status === 'cancelled'">
      <section class="cancelled">
        <BaseCard>
          <template #header>
            <p class="section__eyebrow">已停止</p>
          </template>
          <p class="cancelled__title">已停止这次生成</p>
          <p class="cancelled__text">
            分析没有完成，未生成的内容也没有被保留。你可以按自己的节奏重新开始。
          </p>
          <template #footer>
            <div class="actions">
              <BaseButton variant="primary" @click="retry">重新生成</BaseButton>
              <BaseButton variant="text" @click="goHome">先回首页</BaseButton>
            </div>
          </template>
        </BaseCard>
      </section>
    </template>

    <!-- 结果 -->
    <template v-else-if="result">
      <section class="result">
        <header class="result__header">
          <div class="result__heading">
            <h1 class="result__title">先别急着决定</h1>
            <p class="result__subtitle">不是劝你放弃，而是陪你把代价和选择看清楚。</p>
          </div>
        </header>

        <p class="echo">
          你正在犹豫：<span class="echo__text">{{ question }}</span>
        </p>

        <p v-if="result.riskNotice" class="risk-notice">{{ result.riskNotice }}</p>

        <!-- 澄清分支：信息不足，先问一个关键问题 -->
        <BaseCard v-if="result.needsClarification" class="clarify">
          <template #header>
            <p class="section__eyebrow">还需要一点信息</p>
          </template>
          <div class="clarify__body">
            <p class="clarify__question">{{ result.clarifyingQuestion }}</p>
            <BaseTextarea
              v-model="supplement"
              label="补充说明"
              placeholder="比如：具体想做什么、大概涉及多少钱或多少时间、为什么想现在行动..."
              :rows="3"
              :maxlength="500"
            />
          </div>
          <template #footer>
            <div class="actions">
              <BaseButton variant="primary" :disabled="!canRegenerate()" @click="regenerate">
                重新生成
              </BaseButton>
              <BaseButton variant="text" @click="goHome">先回首页</BaseButton>
            </div>
          </template>
        </BaseCard>

        <!-- 完整分析 -->
        <template v-else>
          <!-- 01 先停一下：核心结论 -->
          <BaseCard class="pause">
            <template #header>
              <p class="section__eyebrow">01 · 先停一下</p>
            </template>
            <p class="pause__ack">{{ result.acknowledgement }}</p>
            <p class="pause__summary">{{ result.motiveSummary }}</p>
          </BaseCard>

          <!-- 02 冷静期建议：突出天数 + 三阶段时间轴 -->
          <BaseCard class="cooling">
            <template #header>
              <p class="section__eyebrow">02 · 冷静期建议</p>
            </template>

            <div class="cooling__head">
              <p class="cooling__days">
                建议 <strong>{{ result.coolingPeriod.suggestedDays }}</strong> 天
              </p>
              <p class="cooling__rationale">{{ result.coolingPeriod.rationale }}</p>
            </div>

            <ol class="cooling__timeline">
              <li class="timeline__step">
                <span class="timeline__dot" aria-hidden="true"></span>
                <p class="timeline__label">现在</p>
                <p class="timeline__desc">先停下来，不马上做决定。</p>
              </li>
              <li class="timeline__step">
                <span class="timeline__dot" aria-hidden="true"></span>
                <p class="timeline__label">冷静期间</p>
                <ul class="timeline__list">
                  <li v-for="item in result.coolingPeriod.duringPeriod" :key="item">{{ item }}</li>
                </ul>
              </li>
              <li class="timeline__step">
                <span class="timeline__dot" aria-hidden="true"></span>
                <p class="timeline__label">重新评估时</p>
                <ul class="timeline__list">
                  <li v-for="item in result.coolingPeriod.revisitConditions" :key="item">
                    {{ item }}
                  </li>
                </ul>
              </li>
            </ol>

            <p class="cooling__note">这里只给建议，不会启动倒计时、提醒或后台计时。</p>
          </BaseCard>

          <!-- 03 可能的动机：卡片化，最多 3 条 -->
          <BaseCard>
            <template #header>
              <p class="section__eyebrow">03 · 可能的动机</p>
            </template>
            <ul class="motive-grid">
              <li v-for="(motive, index) in displayMotives" :key="motive.id" class="motive-card">
                <span class="motive-card__badge" aria-hidden="true">{{ index + 1 }}</span>
                <p class="motive-card__statement">{{ motive.statement }}</p>
                <p class="motive-card__basis">依据：{{ motive.basis }}</p>
              </li>
            </ul>
            <p class="motive__note">{{ result.motivesNote }}</p>
          </BaseCard>

          <!-- 04 需要付出的代价：状态可视化，默认 3 项，可展开 -->
          <BaseCard>
            <template #header>
              <p class="section__eyebrow">04 · 需要付出的代价</p>
            </template>
            <ul class="cost-grid">
              <li
                v-for="cost in displayCosts"
                :key="cost.key"
                class="cost-card"
                :class="cost.status === 'known' ? 'cost-card--known' : 'cost-card--unknown'"
              >
                <div class="cost-card__head">
                  <span class="cost-card__icon" aria-hidden="true">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      stroke-width="1.6"
                      stroke-linecap="round"
                      stroke-linejoin="round"
                      focusable="false"
                    >
                      <template v-if="cost.key === 'time'">
                        <circle cx="12" cy="12" r="9" />
                        <path d="M12 7v5l3 2" />
                      </template>
                      <template v-else-if="cost.key === 'economic'">
                        <circle cx="12" cy="12" r="9" />
                        <path d="M12 7v10" />
                        <path
                          d="M9.5 9.5c0-1 1.1-1.8 2.5-1.8s2.5.8 2.5 1.8-1.1 1.6-2.5 1.8-2.5.8-2.5 1.8 1.1 1.8 2.5 1.8 2.5-.8 2.5-1.8"
                        />
                      </template>
                      <template v-else-if="cost.key === 'opportunity'">
                        <path d="M12 20v-6" />
                        <path d="m12 14-5-6m5 6 5-6" />
                        <path d="M7 8h4m1 0h4" />
                      </template>
                      <template v-else-if="cost.key === 'reversibility'">
                        <path d="M9 14 4 9l5-5" />
                        <path d="M4 9h11a5 5 0 0 1 0 10h-1" />
                      </template>
                      <template v-else>
                        <path
                          d="M10.3 3.9 2 18a2 2 0 0 0 1.7 3h16.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"
                        />
                        <path d="M12 9v4m0 4h.01" />
                      </template>
                    </svg>
                  </span>
                  <div class="cost-card__title">
                    <span class="cost-card__label">{{ cost.label }}</span>
                    <span
                      class="cost-card__tag"
                      :class="cost.status === 'known' ? 'cost-card__tag--known' : 'cost-card__tag--unknown'"
                    >
                      {{ cost.status === 'known' ? '已明确' : '尚待核实' }}
                    </span>
                  </div>
                </div>
                <p v-if="cost.status === 'known'" class="cost-card__text">{{ cost.detail }}</p>
                <p v-else class="cost-card__text cost-card__text--pending">
                  需要核对：{{ cost.toVerify }}
                </p>
              </li>
            </ul>
            <BaseButton
              v-if="hiddenCostCount > 0"
              variant="text"
              class="cost-toggle"
              @click="costsExpanded = !costsExpanded"
            >
              {{ costsExpanded ? '收起成本项' : `展开其余 ${hiddenCostCount} 项` }}
            </BaseButton>
          </BaseCard>

          <!-- 05 更低成本的替代方案：并列比较，最多 2 条 -->
          <BaseCard>
            <template #header>
              <p class="section__eyebrow">05 · 更低成本的替代方案</p>
            </template>
            <ul class="alt-grid">
              <li
                v-for="(alternative, index) in displayAlternatives"
                :key="alternative.id"
                class="alt-card"
              >
                <span class="alt-card__badge" aria-hidden="true">{{ index + 1 }}</span>
                <h3 class="alt-card__title">{{ alternative.title }}</h3>
                <p class="alt-card__desc">{{ alternative.description }}</p>
                <p class="alt-card__signal">验证信号：{{ alternative.validationSignal }}</p>
              </li>
            </ul>
          </BaseCard>

          <!-- 06 待确认信息：只列真正影响决策的内容 -->
          <BaseCard v-if="result.unknowns.length > 0" class="unknowns-card">
            <template #header>
              <p class="section__eyebrow">06 · 还需要确认的信息</p>
            </template>
            <ul class="unknowns__list">
              <li v-for="item in result.unknowns" :key="item">{{ item }}</li>
            </ul>
          </BaseCard>

          <!-- 由你决定下一步：四种操作等权，一次只展开一种 -->
          <section class="decide">
            <p class="section__eyebrow">由你决定下一步</p>
            <div class="decide__entries">
              <BaseButton
                variant="secondary"
                :aria-expanded="activeAction === 'adopt'"
                @click="openAction('adopt')"
              >
                采纳替代方案
              </BaseButton>
              <BaseButton
                variant="secondary"
                :aria-expanded="activeAction === 'modify'"
                @click="openAction('modify')"
              >
                修改方案
              </BaseButton>
              <BaseButton
                variant="secondary"
                :aria-expanded="activeAction === 'cooling'"
                @click="openAction('cooling')"
              >
                设置冷静期
              </BaseButton>
              <BaseButton
                variant="secondary"
                :aria-expanded="activeAction === 'proceed'"
                @click="openAction('proceed')"
              >
                仍决定执行
              </BaseButton>
            </div>

            <!-- 采纳替代方案 -->
            <BaseCard v-if="activeAction === 'adopt'" class="panel">
              <template #header>
                <p class="section__eyebrow">采纳替代方案</p>
              </template>
              <p class="panel__hint">选一条你愿意先试试的方案。确认后会加入「我的行动」。</p>
              <ul class="choice-list">
                <li v-for="alternative in displayAlternatives" :key="alternative.id">
                  <label
                    class="choice"
                    :class="{ 'choice--active': chosenAlternativeId === alternative.id }"
                  >
                    <input
                      v-model="chosenAlternativeId"
                      type="radio"
                      name="adopt-alternative"
                      :value="alternative.id"
                    />
                    <span class="choice__body">
                      <span class="choice__title">{{ alternative.title }}</span>
                      <span class="choice__desc">{{ alternative.description }}</span>
                      <span class="choice__signal">验证信号：{{ alternative.validationSignal }}</span>
                    </span>
                  </label>
                </li>
              </ul>
              <template #footer>
                <div class="actions">
                  <BaseButton variant="secondary" @click="cancelAction">取消</BaseButton>
                  <BaseButton
                    variant="primary"
                    :disabled="!canConfirmAdopt() || submitting"
                    @click="confirmAdopt"
                  >
                    {{ submitting ? '正在加入…' : '确认采纳' }}
                  </BaseButton>
                </div>
              </template>
            </BaseCard>

            <!-- 修改方案 -->
            <BaseCard v-if="activeAction === 'modify'" class="panel">
              <template #header>
                <p class="section__eyebrow">修改方案</p>
              </template>
              <p class="panel__hint">
                可以选一条现有方案作为基础，也可以不选，直接写自己的方案。确认后会加入「我的行动」。
              </p>
              <ul class="choice-list">
                <li>
                  <label
                    class="choice"
                    :class="{ 'choice--active': modifyBaseId === 'custom' }"
                  >
                    <input
                      v-model="modifyBaseId"
                      type="radio"
                      name="modify-base"
                      value="custom"
                      @change="applyModifyBase"
                    />
                    <span class="choice__body">
                      <span class="choice__title">自己写一个新方案</span>
                      <span class="choice__desc">不基于现有方案，从空白开始。</span>
                    </span>
                  </label>
                </li>
                <li v-for="alternative in displayAlternatives" :key="alternative.id">
                  <label
                    class="choice"
                    :class="{ 'choice--active': modifyBaseId === alternative.id }"
                  >
                    <input
                      v-model="modifyBaseId"
                      type="radio"
                      name="modify-base"
                      :value="alternative.id"
                      @change="applyModifyBase"
                    />
                    <span class="choice__body">
                      <span class="choice__title">{{ alternative.title }}</span>
                      <span class="choice__desc">{{ alternative.description }}</span>
                    </span>
                  </label>
                </li>
              </ul>
              <div class="panel__fields">
                <BaseInput
                  v-model="editTitle"
                  label="方案标题"
                  placeholder="给这个方案起一个短标题"
                />
                <BaseTextarea
                  v-model="editDescription"
                  label="方案说明"
                  :rows="3"
                  placeholder="这个方案具体怎么做"
                />
              </div>
              <p v-if="modifyError" class="panel__error">{{ modifyError }}</p>
              <template #footer>
                <div class="actions">
                  <BaseButton variant="secondary" @click="cancelAction">取消</BaseButton>
                  <BaseButton variant="primary" :disabled="submitting" @click="confirmModify">
                    {{ submitting ? '正在加入…' : '保存并加入我的行动' }}
                  </BaseButton>
                </div>
              </template>
            </BaseCard>

            <!-- 设置冷静期 -->
            <BaseCard v-if="activeAction === 'cooling'" class="panel">
              <template #header>
                <p class="section__eyebrow">设置冷静期</p>
              </template>
              <p class="panel__hint">
                建议 {{ result.coolingPeriod.suggestedDays }} 天，你可以按自己的情况调整。确认后会按这个天数生成待办的到期日，不启动倒计时或提醒。
              </p>
              <div class="panel__fields panel__fields--narrow">
                <BaseInput
                  v-model="coolingDaysInput"
                  type="number"
                  label="冷静期天数"
                  placeholder="1 - 90"
                  hint="填写 1 到 90 之间的整数"
                  :error="coolingDaysError || undefined"
                />
              </div>
              <template #footer>
                <div class="actions">
                  <BaseButton variant="secondary" @click="cancelAction">取消</BaseButton>
                  <BaseButton variant="primary" :disabled="submitting" @click="confirmCooling">
                    {{ submitting ? '正在加入…' : '确认设置并加入' }}
                  </BaseButton>
                </div>
              </template>
            </BaseCard>

            <!-- 仍决定执行 -->
            <BaseCard v-if="activeAction === 'proceed'" class="panel">
              <template #header>
                <p class="section__eyebrow">仍决定执行</p>
              </template>
              <p class="panel__hint">
                分析只是参考，最终怎么选由你决定。确认后会按原计划创建一条待办，不会自动提醒。
              </p>
              <div class="panel__fields">
                <BaseTextarea
                  v-model="proceedNote"
                  label="想记下的话（可选）"
                  :rows="2"
                  placeholder="为什么决定现在就做，可以写，也可以不写"
                />
              </div>
              <template #footer>
                <div class="actions">
                  <BaseButton variant="secondary" @click="cancelAction">取消</BaseButton>
                  <BaseButton variant="primary" :disabled="submitting" @click="confirmProceed">
                    {{ submitting ? '正在加入…' : '确认执行' }}
                  </BaseButton>
                </div>
              </template>
            </BaseCard>

            <!-- 确认后的提交结果：加入中 / 已加入 / 失败可重试 -->
            <BaseCard v-if="actionSubmit" class="feedback" role="status">
              <template #header>
                <p class="section__eyebrow">{{ submitEyebrow }}</p>
              </template>
              <template v-if="actionSubmit.status === 'done'">
                <p class="feedback__main">{{ actionSubmit.title }}</p>
                <p class="feedback__line">
                  已创建一条待办，可以在「我的行动」里更新进展或调整状态。
                </p>
                <div class="actions">
                  <BaseButton variant="primary" @click="goActions">去我的行动</BaseButton>
                  <BaseButton variant="text" @click="dismissSubmit">留在这里</BaseButton>
                </div>
              </template>
              <template v-else-if="actionSubmit.status === 'failed'">
                <p class="feedback__main">这次没能加入待办。</p>
                <p class="feedback__line">{{ actionSubmit.message }}</p>
                <div class="actions">
                  <BaseButton variant="secondary" @click="retrySubmit">重试</BaseButton>
                  <BaseButton variant="text" @click="dismissSubmit">先不用</BaseButton>
                </div>
              </template>
              <p v-else class="feedback__line">正在提交，请稍候…</p>
            </BaseCard>
          </section>
        </template>
      </section>
    </template>
  </div>
</template>

<style scoped>
.impulse {
  position: relative;
  display: grid;
  gap: var(--space-8);
  align-content: start;
}

/* 页头叶片：落在页面顶部留白，避开右上角徽标与正文 */
.impulse__leaf {
  position: absolute;
  top: calc(-1 * var(--space-12));
  right: 0;
  opacity: 0.8;
}

/* 陪伴式加载 */
.waiting {
  width: min(100%, 640px);
  margin: 0 auto;
  padding: var(--space-8) 0;
  display: grid;
  justify-items: center;
  gap: var(--space-6);
  text-align: center;
  animation: waiting-enter 450ms ease both;
}

.waiting__visual {
  position: relative;
  width: 88px;
  height: 88px;
}

.waiting__halo {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  background-color: var(--color-apricot);
  opacity: 0.65;
}

.waiting__core {
  position: absolute;
  inset: 22px;
  border: 1px solid var(--color-accent);
  border-radius: 50%;
  background-color: var(--color-surface);
}

.waiting__dot {
  position: absolute;
  width: 9px;
  height: 9px;
  border-radius: 50%;
  background-color: var(--color-accent);
  animation: waiting-drift 560ms ease-in-out infinite alternate;
}

.waiting__dot--one {
  top: 8px;
  left: 40px;
}

.waiting__dot--two {
  top: 38px;
  right: 6px;
  background-color: var(--color-terracotta);
  animation-delay: 120ms;
}

.waiting__dot--three {
  bottom: 10px;
  left: 14px;
  background-color: var(--color-leaf);
  animation-delay: 240ms;
}

.waiting__heading {
  display: grid;
  gap: var(--space-2);
}

.waiting__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.waiting__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.waiting-card {
  width: 100%;
  text-align: left;
}

.waiting-card__question {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  line-height: var(--leading-heading);
  color: var(--color-primary);
  animation: waiting-copy-in 320ms ease both;
}

.waiting-card__hint {
  margin: var(--space-3) 0 0;
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
  color: var(--color-text);
  line-height: var(--leading-body);
  animation: waiting-copy-in 320ms ease both;
}

.waiting-card__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-4);
  margin-top: var(--space-4);
}

.waiting-card__note {
  margin: var(--space-4) 0 0;
  padding-top: var(--space-3);
  border-top: 1px dashed var(--color-border);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-caption);
}

.waiting__note {
  min-height: 1.65em;
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

@keyframes waiting-enter {
  from {
    opacity: 0;
    transform: translateY(10px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes waiting-copy-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

@keyframes waiting-drift {
  from {
    opacity: 0.45;
    transform: translateY(2px);
  }
  to {
    opacity: 1;
    transform: translateY(-2px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .waiting,
  .waiting-card__question,
  .waiting-card__hint,
  .waiting__dot {
    animation: none;
  }
}

/* 流式生成预览：不加动效，避免生成过程中闪烁 */
.stream {
  display: grid;
  gap: var(--space-4);
}

.stream__header {
  display: grid;
  gap: var(--space-2);
  margin-bottom: var(--space-2);
}

.stream__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.stream__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.stream-card__text {
  margin: 0;
  color: var(--color-text);
  line-height: var(--leading-body);
  white-space: pre-line;
}

.stream-card__text--draft {
  color: var(--color-text-muted);
}

.stream__ellipsis {
  color: var(--color-text-muted);
}

.stream-card--active {
  border-style: dashed;
  border-color: var(--color-accent);
}

.stream-card__meta {
  margin: var(--space-2) 0 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-caption);
}

.stream__actions {
  display: flex;
  gap: var(--space-3);
}

.stream__note {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-caption);
}

/* 用户主动停止：中性提示，不用错误色 */
.cancelled__title {
  margin: 0 0 var(--space-2);
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.cancelled__text {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.result {
  display: grid;
  gap: var(--space-8);
}

/* 结果模块轻量入场：仅淡入 + 上移，无旋转/闪烁/弹跳；
   prefers-reduced-motion 由全局 base.css 归零动画时长，此处无需额外处理 */
@keyframes result-rise {
  from {
    opacity: 0;
    transform: translateY(12px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.result > * {
  animation: result-rise 0.45s ease both;
}

.result > *:nth-child(1) {
  animation-delay: 0.02s;
}
.result > *:nth-child(2) {
  animation-delay: 0.08s;
}
.result > *:nth-child(3) {
  animation-delay: 0.14s;
}
.result > *:nth-child(4) {
  animation-delay: 0.2s;
}
.result > *:nth-child(5) {
  animation-delay: 0.26s;
}
.result > *:nth-child(6) {
  animation-delay: 0.32s;
}
.result > *:nth-child(7) {
  animation-delay: 0.38s;
}
.result > *:nth-child(8) {
  animation-delay: 0.44s;
}

.result__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.result__heading {
  display: grid;
  gap: var(--space-2);
}

.result__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-display);
  color: var(--color-primary);
}

.result__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.echo {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.echo__text {
  color: var(--color-primary);
  font-style: italic;
}

/* AI 语义判断的风险提示：只在返回非空时展示 */
.risk-notice {
  margin: 0;
  padding: var(--space-3) var(--space-4);
  border-left: 2px solid var(--color-terracotta);
  border-radius: var(--radius-sm);
  background-color: var(--color-apricot);
  font-size: var(--text-ui);
  line-height: var(--leading-body);
  color: var(--color-terracotta-text);
}

/* 区块小标题 */
.section__eyebrow {
  margin: 0;
  font-size: var(--text-caption);
  letter-spacing: 1px;
  color: var(--color-text-muted);
}

/* 01 先停一下 */
.pause__ack {
  margin: 0 0 var(--space-3);
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.pause__summary {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

/* 03 动机：小卡片并列，最多 3 条 */
.motive-grid {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
}

.motive-card {
  position: relative;
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  padding-left: calc(var(--space-4) + 28px + var(--space-3));
  background-color: var(--color-apricot);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-input);
}

.motive-card__badge {
  position: absolute;
  top: var(--space-4);
  left: var(--space-4);
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  font-family: var(--font-serif-cn);
  font-size: var(--text-caption);
  color: var(--color-surface);
  background-color: var(--color-accent);
}

.motive-grid .motive-card:nth-child(2) .motive-card__badge {
  background-color: var(--color-terracotta);
}

.motive-grid .motive-card:nth-child(3) .motive-card__badge {
  background-color: var(--color-leaf);
}

.motive-card__statement {
  margin: 0;
  font-size: var(--text-ui);
  font-weight: 600;
  line-height: var(--leading-ui);
  color: var(--color-primary);
}

.motive-card__basis {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-caption);
}

.motive__note {
  margin: var(--space-4) 0 0;
  padding-top: var(--space-3);
  border-top: 1px dashed var(--color-border);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: 1.6;
}

/* 04 成本：按 key 显示图标，按状态区分颜色，默认 3 项可展开 */
.cost-grid {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: var(--space-4);
}

.cost-card {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  background-color: var(--color-surface);
  border: 1px solid var(--color-border);
  border-left-width: 3px;
  border-radius: var(--radius-input);
}

.cost-card--known {
  border-left-color: var(--color-status-done);
}

.cost-card--unknown {
  border-left-color: var(--color-terracotta);
}

.cost-card__head {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.cost-card__icon {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  flex-shrink: 0;
  border-radius: 50%;
  color: var(--color-primary-soft);
  background-color: var(--color-apricot);
}

.cost-card__icon svg {
  width: 18px;
  height: 18px;
}

.cost-card--unknown .cost-card__icon {
  color: var(--color-terracotta-text);
}

.cost-card__title {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.cost-card__label {
  font-size: var(--text-ui);
  font-weight: 600;
  color: var(--color-text);
}

.cost-card__tag {
  padding: 0 var(--space-2);
  border-radius: var(--radius-pill);
  font-size: var(--text-caption);
  line-height: 1.8;
  white-space: nowrap;
}

.cost-card__tag--known {
  background-color: var(--color-apricot);
  color: var(--color-primary);
}

.cost-card__tag--unknown {
  border: 1px solid var(--color-terracotta);
  color: var(--color-terracotta-text);
}

.cost-card__text {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text);
  line-height: var(--leading-body);
}

.cost-card__text::before {
  margin-right: var(--space-2);
}

.cost-card--known .cost-card__text::before {
  content: "✓";
  color: var(--color-status-done);
}

.cost-card--unknown .cost-card__text {
  color: var(--color-text-muted);
}

.cost-card--unknown .cost-card__text::before {
  content: "□";
  color: var(--color-terracotta-text);
}

.cost-toggle {
  margin-top: var(--space-3);
}

/* 05 替代方案：并列比较，最多 2 条 */
.alt-grid {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-4);
}

.alt-card {
  position: relative;
  display: grid;
  gap: var(--space-2);
  padding: var(--space-4);
  padding-left: calc(var(--space-4) + 28px + var(--space-3));
  background-color: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-input);
}

.alt-card__badge {
  position: absolute;
  top: var(--space-4);
  left: var(--space-4);
  width: 28px;
  height: 28px;
  display: grid;
  place-items: center;
  border-radius: 50%;
  font-family: var(--font-serif-cn);
  font-size: var(--text-caption);
  color: var(--color-surface);
  background-color: var(--color-accent);
}

.alt-grid .alt-card:nth-child(2) .alt-card__badge {
  background-color: var(--color-terracotta);
}

.alt-card__title {
  margin: 0;
  font-size: var(--text-card-title);
  line-height: var(--leading-card-title);
  color: var(--color-primary);
}

.alt-card__desc {
  margin: 0;
  color: var(--color-text);
  line-height: var(--leading-body);
}

.alt-card__signal {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-caption);
}

.unknowns__list {
  margin: 0;
  padding-left: var(--space-4);
  display: grid;
  gap: var(--space-2);
  font-size: var(--text-ui);
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

/* 02 冷静期：三阶段时间轴 */
.cooling {
  border-color: var(--color-accent);
}

.cooling__head {
  display: grid;
  gap: var(--space-2);
}

.cooling__days {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text-muted);
}

.cooling__days strong {
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  line-height: 1;
  color: var(--color-primary);
}

.cooling__rationale {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.cooling__timeline {
  list-style: none;
  margin: var(--space-6) 0 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
  position: relative;
}

.cooling__timeline::before {
  content: "";
  position: absolute;
  top: 7px;
  left: 7px;
  right: 7px;
  height: 2px;
  background-color: var(--color-border);
}

.timeline__step {
  position: relative;
  z-index: 1;
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  text-align: center;
}

.timeline__dot {
  width: 14px;
  height: 14px;
  border-radius: 50%;
  background-color: var(--color-accent);
  border: 3px solid var(--color-surface);
  box-shadow: 0 0 0 1px var(--color-accent);
}

.timeline__label {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-ui);
  color: var(--color-primary);
}

.timeline__desc {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-caption);
}

.timeline__list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: var(--space-1);
  justify-items: center;
  font-size: var(--text-caption);
  color: var(--color-text);
  line-height: var(--leading-caption);
}

.cooling__note {
  margin: var(--space-4) 0 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

/* 由你决定下一步 */
.decide {
  display: grid;
  gap: var(--space-4);
}

.decide__entries {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}

.panel__hint {
  margin: 0 0 var(--space-4);
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

/* 单选方案列表 */
.choice-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: var(--space-3);
}

.choice {
  display: flex;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-input);
  cursor: pointer;
  transition:
    border-color var(--transition-fast),
    background-color var(--transition-fast);
}

.choice:hover {
  border-color: var(--color-accent);
}

.choice--active {
  border-color: var(--color-accent);
  background-color: var(--color-apricot);
}

.choice input {
  margin-top: 3px;
  accent-color: var(--color-accent);
}

.choice__body {
  display: grid;
  gap: var(--space-1);
}

.choice__title {
  font-size: var(--text-ui);
  color: var(--color-primary);
}

.choice__desc {
  font-size: var(--text-ui);
  color: var(--color-text);
  line-height: var(--leading-body);
}

.choice__signal {
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: 1.6;
}

/* 面板字段 */
.panel__fields {
  display: grid;
  gap: var(--space-4);
  margin-top: var(--space-4);
}

.panel__fields--narrow {
  max-width: 280px;
}

.panel__error {
  margin: var(--space-3) 0 0;
  font-size: var(--text-caption);
  color: var(--color-terracotta-text);
}

/* 演示反馈卡 */
.feedback {
  border-color: var(--color-accent);
}

.feedback__main {
  margin: 0 0 var(--space-2);
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.feedback__line {
  margin: 0 0 var(--space-1);
  color: var(--color-text);
  line-height: var(--leading-body);
}

/* 反馈卡内的按钮组与面板保持一致，留出一点上间距 */
.feedback .actions {
  margin-top: var(--space-4);
}

/* 澄清 */
.clarify__body {
  display: grid;
  gap: var(--space-4);
}

.clarify__question {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}

@media (max-width: 860px) {
  .motive-grid,
  .alt-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  /* 时间轴：横向 → 纵向，节点在左、内容在右 */
  .cooling__timeline {
    grid-template-columns: minmax(0, 1fr);
    gap: 0;
  }

  .cooling__timeline::before {
    display: none;
  }

  .timeline__step {
    grid-template-columns: 28px 1fr;
    justify-items: start;
    text-align: left;
    column-gap: var(--space-3);
    align-items: start;
    padding-bottom: var(--space-6);
  }

  .timeline__step:last-child {
    padding-bottom: 0;
  }

  .timeline__dot {
    grid-column: 1;
    justify-self: center;
  }

  .timeline__label,
  .timeline__desc,
  .timeline__list {
    grid-column: 2;
  }

  .timeline__list {
    justify-items: start;
  }

  .timeline__step:not(:last-child)::after {
    content: "";
    position: absolute;
    left: 13px;
    top: 14px;
    bottom: 0;
    width: 2px;
    background-color: var(--color-border);
  }

  .result__header {
    flex-direction: column;
  }

  .decide__entries {
    flex-direction: column;
    align-items: stretch;
  }
}
</style>
