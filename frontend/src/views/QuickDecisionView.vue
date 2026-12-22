<script setup lang="ts">
import { nextTick, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import BaseTextarea from '../components/base/BaseTextarea.vue'
import AnswerBottle from '../components/decor/AnswerBottle.vue'
import DotCluster from '../components/decor/DotCluster.vue'
import { fetchQuickDecision } from '../api/decisions'
import { toErrorMessage } from '../api/http'
import type { QuickDecisionResult } from '../types/quickDecision'

type PageStatus = 'empty' | 'loading' | 'ready' | 'error'

const route = useRoute()
const router = useRouter()

/** 从路由 query.q 读取的原始问题，trim 后使用 */
const question = ref('')
/** 页面状态机：空态 / 加载中 / 结果态 / 错误态 */
const status = ref<PageStatus>('empty')
/** 后端 AI 返回的快速决定结果 */
const result = ref<QuickDecisionResult | null>(null)
/** 请求失败提示 */
const errorMessage = ref('')
/** 用户在澄清分支里的补充输入（v-model） */
const supplement = ref('')
/** 是否已点击瓶子揭晓答案并进入结果展示 */
const revealed = ref(false)
/** 抽取动画进行中：锁定重复点击，动画结束前不显示结果卡 */
const drawing = ref(false)
/** 瓶子区淡出阶段：让位给结果卡 */
const stageLeaving = ref(false)
/** 动画结束的唯一保障：JS 定时器（不依赖 CSS 动画事件） */
let drawTimer: number | null = null
/** 仅键盘触发抽取时，在结果渲染后把焦点移到答案标题 */
let shouldFocusAnswer = false
const answerTitle = ref<HTMLParagraphElement | null>(null)
/** 快速决定请求序号：切换问题/离开页面时让旧响应失效，避免污染当前会话 */
let quickRequestSeq = 0

// ---- 确认状态：只做页面内反馈，不写入任何后端数据 ----
const confirmed = ref(false)

function clearDrawTimer() {
  if (drawTimer !== null) {
    window.clearTimeout(drawTimer)
    drawTimer = null
  }
}

function invalidatePendingRequest() {
  quickRequestSeq += 1
}

function prefersReducedMotion() {
  return (
    typeof window !== 'undefined' &&
    window.matchMedia('(prefers-reduced-motion: reduce)').matches
  )
}

/** 请求真实 AI；失败时保留错误态，不回退本地随机答案 */
async function loadQuick(text: string, supplementText: string = '') {
  if (!text) {
    status.value = 'empty'
    result.value = null
    errorMessage.value = ''
    return
  }

  const seq = ++quickRequestSeq
  status.value = 'loading'
  result.value = null
  errorMessage.value = ''
  supplement.value = ''
  revealed.value = false
  drawing.value = false
  stageLeaving.value = false
  shouldFocusAnswer = false
  confirmed.value = false
  clearDrawTimer()

  try {
    const next = await fetchQuickDecision(text, supplementText || undefined)
    if (seq !== quickRequestSeq) return
    result.value = next
    status.value = 'ready'
  } catch (error) {
    if (seq !== quickRequestSeq) return
    errorMessage.value = toErrorMessage(error) || '这次答案没有生成成功，可以再试一次。'
    status.value = 'error'
  }
}

/** 路由 query.q → 页面状态的映射 */
function syncFromQuery() {
  const raw = route.query.q
  const text = typeof raw === 'string' ? raw.trim() : ''
  question.value = text
  revealed.value = false
  drawing.value = false
  stageLeaving.value = false
  shouldFocusAnswer = false
  confirmed.value = false
  clearDrawTimer()
  if (!text) {
    invalidatePendingRequest()
    status.value = 'empty'
    result.value = null
    errorMessage.value = ''
    return
  }
  void loadQuick(text)
}

// 首次进入 + 路由 query 变化（同一页面内切换问题）
syncFromQuery()
watch(() => route.query.q, syncFromQuery)

function goHome() {
  router.push({ name: 'home' })
}

function continueToDeep() {
  router.push({ name: 'deep', query: { q: question.value } })
}

/** "重新决定"：重新请求 AI，不创建任何行动记录。 */
function regenerate() {
  confirmed.value = false
  void loadQuick(question.value)
}

function retryQuick() {
  confirmed.value = false
  void loadQuick(question.value)
}

function markKeyboardReveal() {
  shouldFocusAnswer = true
}

/** 展示结果；键盘触发时等标题真实挂载后再接收焦点 */
async function presentResult() {
  const moveFocus = shouldFocusAnswer
  shouldFocusAnswer = false
  revealed.value = true
  if (!moveFocus) return
  await nextTick()
  if (revealed.value) answerTitle.value?.focus()
}

/** 是否可以点击瓶子揭晓：必须已有正常 AI 结果，且不是澄清/加载/已揭晓 */
function canReveal() {
  return status.value === 'ready' && result.value !== null && !result.value.needsClarification
}

/**
 * 点击瓶子：先播抽取动画，再展示后端返回的真实结果。
 * - 结果来自 AI 请求，动画不影响业务数据；
 * - 动画期间（drawing）忽略重复点击，按钮同时 disabled；
 * - 结束由 JS 定时器兜底，即使 CSS 过渡中断也不会卡在 drawing；
 * - prefers-reduced-motion 时跳过动画直接出结果。
 */
function revealAnswer(event: MouseEvent) {
  if (!canReveal() || revealed.value || drawing.value) return
  // 原生键盘 click 的 detail 为 0；鼠标/触摸不得继承可能残留的键盘标记
  shouldFocusAnswer = shouldFocusAnswer && event.detail === 0
  if (prefersReducedMotion()) {
    void presentResult()
    return
  }
  drawing.value = true
  clearDrawTimer()
  // 0–320ms：软木塞轻抬、纸条上浮；320–460ms：瓶子区淡出；460ms 起结果卡淡入（约 140ms）
  drawTimer = window.setTimeout(() => {
    stageLeaving.value = true
    drawTimer = window.setTimeout(() => {
      void presentResult()
      drawing.value = false
      stageLeaving.value = false
      drawTimer = null
    }, 140)
  }, 320)
}

onUnmounted(() => {
  invalidatePendingRequest()
  clearDrawTimer()
  shouldFocusAnswer = false
})

// ---- 澄清分支 ----

const canSubmitSupplement = () => supplement.value.trim().length > 0

/** 补充信息后重新请求 AI */
function regenerateWithSupplement() {
  if (!canSubmitSupplement()) return
  const text = supplement.value.trim()
  supplement.value = ''
  void loadQuick(question.value, text)
}

/**
 * "确定，就这么办"：快速决定不保存历史记录，也不创建待办。
 * 点击后只显示一句鼓励语，并结束本次流程。
 */
const confirmToast = ref<string>('')
let confirmToastTimer: number | null = null

function showConfirmToast(message: string) {
  confirmToast.value = message
  if (confirmToastTimer !== null) window.clearTimeout(confirmToastTimer)
  confirmToastTimer = window.setTimeout(() => {
    confirmToast.value = ''
    confirmToastTimer = null
  }, 3500)
}

function confirmDecision() {
  if (!result.value || result.value.needsClarification || confirmed.value) return
  confirmed.value = true
  showConfirmToast('落子无悔，既已决定，便向前走吧。')
}
</script>

<template>
  <div class="quick">
    <DotCluster class="quick__dots" width="120px" height="48px" :opacity="0.15" />
    <!-- 空状态：直接访问 /quick，无 q 参数 -->
    <section v-if="status === 'empty'" class="empty">
      <h1 class="empty__title">给我一个答案</h1>
      <p class="empty__desc">
        从首页写下你正在犹豫的小事，选择「快速决定」，这里会直接给你一个答案。
      </p>
      <BaseButton variant="primary" @click="goHome">回到首页开始</BaseButton>
    </section>

    <!-- 结果展示：真实 AI 结果 + 瓶子揭晓动画 -->
    <section v-else class="result">
      <header class="result__header">
        <div class="result__heading">
          <h1 class="result__title">给我一个答案</h1>
          <p class="result__subtitle">别想太久，这次先听一个答案。</p>
        </div>
      </header>

      <!-- 请求失败：展示错误和重试入口，不显示随机答案 -->
      <BaseCard v-if="status === 'error'" class="error-card">
        <template #header>
          <p class="echo">
            你在问：<span class="echo__text">{{ question }}</span>
          </p>
        </template>
        <div class="error-card__body">
          <p class="error-card__title">这次答案没有生成成功</p>
          <p class="error-card__message">{{ errorMessage }}</p>
        </div>
        <template #footer>
          <div class="actions">
            <BaseButton variant="primary" @click="retryQuick">再试一次</BaseButton>
            <BaseButton variant="text" @click="goHome">先回首页</BaseButton>
          </div>
        </template>
      </BaseCard>

      <!-- 澄清分支：AI 判断信息不足，请用户补充后重新请求 -->
      <BaseCard v-else-if="result?.needsClarification" class="clarify">
        <template #header>
          <p class="echo">
            你在问：<span class="echo__text">{{ question }}</span>
          </p>
        </template>
        <div class="clarify__body">
          <p class="clarify__q">{{ result.clarifyingQuestion }}</p>
          <BaseTextarea
            v-model="supplement"
            label="补充一些信息"
            placeholder="比如：具体是什么事、你现在的情况..."
            :rows="3"
            :maxlength="300"
          />
        </div>
        <template #footer>
          <div class="actions">
            <BaseButton
              variant="primary"
              :disabled="!canSubmitSupplement()"
              @click="regenerateWithSupplement"
            >
              帮我决定
            </BaseButton>
            <BaseButton variant="text" @click="goHome">先回首页</BaseButton>
          </div>
        </template>
      </BaseCard>

      <!-- 等待抽取：瓶子 + 抽取动画；加载中禁用点击 -->
      <div
        v-else-if="!revealed"
        class="bottle-stage"
        :class="{ 'is-leaving': stageLeaving }"
        :aria-busy="drawing || status === 'loading'"
      >
        <p class="bottle-question">
          你在问：<span class="bottle-question__text">{{ question }}</span>
        </p>
        <button
          type="button"
          class="bottle"
          :disabled="!canReveal() || drawing"
          aria-label="抽一张答案，看看今天的答案"
          @keydown.enter="markKeyboardReveal"
          @keydown.space="markKeyboardReveal"
          @click="revealAnswer"
        >
          <AnswerBottle :drawing="drawing" />
        </button>
        <div class="bottle-copy">
          <p class="bottle-prompt">抽一张答案</p>
          <p class="bottle-hint">
            {{ status === 'loading' ? '正在帮你想清楚…' : drawing ? '正在抽取…' : '轻轻点击瓶子，看看今天的答案。' }}
          </p>
        </div>
        <button type="button" class="secondary-link" @click="continueToDeep">
          还想再想想？继续追问 → 深度思考
        </button>
      </div>

      <!-- 普通结果分支 -->
      <Transition v-else name="answer">
        <BaseCard>
          <template #header>
            <p class="echo">
              你在问：<span class="echo__text">{{ question }}</span>
            </p>
          </template>

          <div class="verdict">
            <p class="verdict__label">答案是</p>
            <p ref="answerTitle" class="verdict__text" tabindex="-1">{{ result?.mainDirection }}</p>
            <p class="verdict__reason">{{ result?.reason }}</p>
            <p v-if="result?.nextStep" class="verdict__next">下一步：{{ result.nextStep }}</p>
            <p v-if="result?.riskNotice" class="verdict__risk">{{ result.riskNotice }}</p>
          </div>

          <template #footer>
            <div class="actions actions--center">
              <BaseButton
                variant="primary"
                :disabled="confirmed"
                @click="confirmDecision"
              >
                {{ confirmed ? '已确定' : '确定，就这么办' }}
              </BaseButton>
              <BaseButton variant="secondary" @click="regenerate">
                换一个建议
              </BaseButton>
            </div>
            <button v-if="confirmed" type="button" class="secondary-link" @click="goHome">
              回到首页 →
            </button>
            <button type="button" class="secondary-link" @click="continueToDeep">
              还想再想想？继续追问 → 深度思考
            </button>
            <p v-if="confirmToast" class="toast" role="status" aria-live="polite">
              {{ confirmToast }}
            </p>
          </template>
        </BaseCard>
      </Transition>
    </section>
  </div>
</template>

<style scoped>
.quick {
  position: relative;
  display: grid;
  gap: var(--space-8);
  align-content: start;
}

/* 页头波点：落在页面顶部留白，避开右上角徽标 */
.quick__dots {
  top: calc(-1 * var(--space-12));
}

/* 空状态 */
.empty {
  display: grid;
  gap: var(--space-4);
  justify-items: start;
  padding: var(--space-12) 0;
  max-width: 640px;
}

.empty__title {
  font-family: var(--font-serif-cn);
  font-size: var(--text-display);
  color: var(--color-primary);
}

.empty__desc {
  color: var(--color-text-muted);
  max-width: var(--layout-prose);
  line-height: var(--leading-body);
}

/* 结果 */
.result {
  display: grid;
  gap: var(--space-6);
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

.result__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.result__title {
  font-family: var(--font-serif-cn);
  font-size: var(--text-display);
  color: var(--color-primary);
  margin: 0;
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

/* 错误态 */
.error-card {
  border-color: var(--color-terracotta);
}

.error-card__body {
  display: grid;
  gap: var(--space-2);
}

.error-card__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  font-weight: 600;
  color: var(--color-terracotta-text);
}

.error-card__message {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

/* 答案区：一个大字结果 + 一句理由 */
.verdict {
  display: grid;
  gap: var(--space-3);
  justify-items: center;
  text-align: center;
  padding: var(--space-4) 0;
}

.verdict__label {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  letter-spacing: 2px;
}

.verdict__text {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-display);
  font-weight: 600;
  color: var(--color-primary);
  line-height: var(--leading-heading);
}

.verdict__reason {
  margin: 0;
  max-width: var(--layout-prose);
  text-align: left;
  font-size: var(--text-ui);
  color: var(--color-text);
  line-height: var(--leading-body);
}

.verdict__next,
.verdict__risk {
  margin: 0;
  max-width: var(--layout-prose);
  text-align: left;
  font-size: var(--text-caption);
  line-height: var(--leading-body);
}

.verdict__next {
  color: var(--color-text-muted);
}

.verdict__risk {
  color: var(--color-terracotta-text);
}

/* 次要入口：不与两个主按钮争夺注意力 */
.secondary-link {
  display: block;
  margin: var(--space-4) auto 0;
  padding: 0;
  border: 0;
  background: none;
  font-family: inherit;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  cursor: pointer;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.secondary-link:hover {
  color: var(--color-accent-text);
}

.secondary-link:focus-visible {
  outline: 2px solid var(--color-accent);
  outline-offset: 2px;
}

/* 「瓶中答案」等待区：瓶子为主视觉，问题在上、提示在下 */
.bottle-stage {
  display: grid;
  justify-items: center;
  gap: var(--space-4);
  padding: var(--space-6) 0 var(--space-8);
  text-align: center;
}

.bottle-question {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

.bottle-question__text {
  color: var(--color-primary);
  font-style: italic;
}

/* 瓶子区淡出：给结果卡让位 */
.bottle-stage.is-leaving {
  opacity: 0;
  transform: translateY(-6px);
  transition:
    opacity 140ms ease,
    transform 140ms ease;
  pointer-events: none;
}

/* 瓶子按钮：仅做轻微静态反馈，不含抽取动画 */
.bottle {
  width: min(300px, 70vw);
  padding: 0;
  border: 0;
  background: none;
  cursor: pointer;
  border-radius: var(--radius-card);
}

.bottle :deep(.bottle-svg) {
  transition: transform 220ms ease;
}

.bottle:hover :deep(.bottle-svg) {
  transform: translateY(-3px);
}

.bottle:active :deep(.bottle-svg) {
  transform: translateY(-1px) scale(0.995);
}

.bottle:focus-visible {
  outline: 2px solid var(--color-accent);
  outline-offset: 6px;
}

/* 抽取动画期间锁定：禁用重复点击，取消悬停位移 */
.bottle:disabled {
  cursor: default;
}

.bottle:disabled :deep(.bottle-svg) {
  transform: none;
}

.bottle-copy {
  display: grid;
  gap: var(--space-2);
}

.bottle-prompt {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  color: var(--color-primary);
  letter-spacing: 1px;
}

.bottle-hint {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-text-muted);
}

/* 底部操作按钮行 */
.actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}

/* 结果卡：按钮与答案区对齐居中 */
.actions--center {
  justify-content: center;
}

/* 页面内轻量提示（保存这个决定） */
.toast {
  margin: var(--space-3) 0 0;
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-sm);
  background-color: var(--color-bg);
  border: 1px dashed var(--color-border);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: 1.6;
}

.toast--error {
  border-color: var(--color-terracotta);
  color: var(--color-terracotta-text);
}

/* 澄清分支卡片 */
.clarify {
  border-color: var(--color-accent);
}

.clarify__body {
  display: grid;
  gap: var(--space-4);
}

.clarify__q {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  font-weight: 600;
  color: var(--color-primary);
}

/* 结果卡淡入：与瓶子区淡出衔接，整体落在 600ms 内 */
.answer-enter-active {
  transition:
    opacity 140ms ease,
    transform 140ms ease;
}

.answer-enter-from {
  opacity: 0;
  transform: translateY(8px);
}
</style>
