<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import EmptyState from '../components/base/EmptyState.vue'
import ErrorState from '../components/base/ErrorState.vue'
import LoadingState from '../components/base/LoadingState.vue'
import ConfirmDialog from '../components/base/ConfirmDialog.vue'
import GrowthCardDialog from '../components/base/GrowthCardDialog.vue'
import DotCluster from '../components/decor/DotCluster.vue'
import {
  createGrowthCard,
  deleteGrowthCard,
  fetchGrowthCards,
  updateGrowthCard,
} from '../api/growthCards'
import { fetchCompletedTodos, formatCompletedDate } from '../api/todos'
import {
  deleteDecision,
  fetchDecisions,
  formatDecisionDate,
  type DecisionRecord,
} from '../api/decisions'
import { ApiError, toErrorMessage } from '../api/http'
import type { GrowthCardFormValue, GrowthCardRecord } from '../types/growth'
import type { TodoItem } from '../types/todo'

/** 完成记录：来自「我的行动」里被标记完成的待办 */
const completedTodos = ref<TodoItem[]>([])
const completedLoading = ref(false)
const completedError = ref('')

async function loadCompletedTodos(): Promise<void> {
  completedLoading.value = true
  completedError.value = ''
  try {
    completedTodos.value = await fetchCompletedTodos()
  } catch (err) {
    completedError.value = toErrorMessage(err)
  } finally {
    completedLoading.value = false
  }
}

/** 能力卡片：来自真实接口 GET /growth-cards */
const growthCards = ref<GrowthCardRecord[]>([])
const growthCardsLoading = ref(false)
const growthCardsError = ref('')

async function loadGrowthCards(): Promise<void> {
  growthCardsLoading.value = true
  growthCardsError.value = ''
  try {
    growthCards.value = await fetchGrowthCards()
  } catch (err) {
    growthCardsError.value = toErrorMessage(err)
  } finally {
    growthCardsLoading.value = false
  }
}

/** 历史决定：来自真实接口 GET /decisions，仅用于查看与删除 */
const decisions = ref<DecisionRecord[]>([])
const decisionsLoading = ref(false)
const decisionsError = ref('')

async function loadDecisions(): Promise<void> {
  decisionsLoading.value = true
  decisionsError.value = ''
  try {
    decisions.value = await fetchDecisions()
  } catch (err) {
    decisionsError.value = toErrorMessage(err)
  } finally {
    decisionsLoading.value = false
  }
}

/** sourceTodoId → 卡片；用于判断完成记录是否已沉淀 */
const cardByTodoId = computed(
  () => new Map(growthCards.value.map((card) => [card.sourceTodoId, card])),
)
const settledTodoIds = computed(() => new Set(cardByTodoId.value.keys()))

onMounted(() => {
  void loadCompletedTodos()
  void loadGrowthCards()
  void loadDecisions()
})

const stats = computed(() => ({
  cards: growthCards.value.length,
  proofs: growthCards.value.filter((card) => card.proofLink !== null).length,
  completed: completedTodos.value.length,
}))

/**
 * 补充沉淀：行动已完成，直接创建成长卡片。
 * 「暂时跳过」在本页等价于关闭弹窗，不做任何写入。
 */
const supplementDialogOpen = ref(false)
const supplementTarget = ref<TodoItem | null>(null)
const supplementSubmitting = ref(false)
const supplementError = ref('')
const supplementFeedback = ref('')

function openSupplement(todo: TodoItem): void {
  if (supplementSubmitting.value || settledTodoIds.value.has(todo.id)) return
  supplementTarget.value = todo
  supplementError.value = ''
  supplementFeedback.value = ''
  supplementDialogOpen.value = true
}

function closeSupplementDialog(): void {
  if (supplementSubmitting.value) return
  supplementDialogOpen.value = false
  supplementTarget.value = null
  supplementError.value = ''
}

async function saveSupplement(value: GrowthCardFormValue): Promise<void> {
  const target = supplementTarget.value
  if (!target || supplementSubmitting.value) return
  supplementSubmitting.value = true
  supplementError.value = ''
  supplementFeedback.value = ''
  try {
    await createGrowthCard({
      sourceTodoId: target.id,
      name: value.name,
      achievement: value.achievement,
      reflection: value.reflection,
    })
    supplementDialogOpen.value = false
    supplementTarget.value = null
    supplementFeedback.value = '已补充成果沉淀。'
    await Promise.all([loadGrowthCards(), loadCompletedTodos()])
  } catch (err) {
    if (
      err instanceof ApiError &&
      (err.code === 'INVALID_STATE_TRANSITION' || err.code === 'TODO_NOT_FOUND')
    ) {
      supplementDialogOpen.value = false
      supplementTarget.value = null
      await loadCompletedTodos()
      supplementFeedback.value = '这项行动状态已变化，已为你刷新列表。'
    } else {
      supplementError.value = toErrorMessage(err)
    }
  } finally {
    supplementSubmitting.value = false
  }
}

/**
 * 编辑能力卡片：复用同一个 GrowthCardDialog（edit 模式）。
 * 仅允许修改名称、成果、复盘与证明链接。
 */
const editDialogOpen = ref(false)
const editTarget = ref<GrowthCardRecord | null>(null)
const editSubmitting = ref(false)
const editError = ref('')

const cardFeedback = ref('')
const cardFeedbackIsError = ref(false)

const editInitialValue = computed<GrowthCardFormValue | null>(() => {
  const card = editTarget.value
  if (!card) return null
  return {
    name: card.name,
    achievement: card.achievement,
    reflection: card.reflection,
    proofLink: card.proofLink,
  }
})

function setCardFeedback(message: string, isError = false): void {
  cardFeedback.value = message
  cardFeedbackIsError.value = isError
}

function openEdit(card: GrowthCardRecord): void {
  if (editSubmitting.value) return
  editTarget.value = card
  editError.value = ''
  setCardFeedback('')
  editDialogOpen.value = true
}

async function saveEdit(value: GrowthCardFormValue): Promise<void> {
  const target = editTarget.value
  if (!target || editSubmitting.value) return
  editSubmitting.value = true
  editError.value = ''
  try {
    await updateGrowthCard({
      id: target.id,
      name: value.name,
      achievement: value.achievement,
      reflection: value.reflection,
      proofLink: value.proofLink ?? null,
    })
    editDialogOpen.value = false
    editTarget.value = null
    setCardFeedback('能力卡片已更新。')
    await loadGrowthCards()
  } catch (err) {
    if (err instanceof ApiError && err.code === 'GROWTH_CARD_NOT_FOUND') {
      editDialogOpen.value = false
      editTarget.value = null
      await loadGrowthCards()
      setCardFeedback('这张卡片已不存在，已为你刷新。')
    } else {
      editError.value = toErrorMessage(err)
    }
  } finally {
    editSubmitting.value = false
  }
}

/**
 * 删除能力卡片：物理删除，来源行动保留并回到「待沉淀」。
 */
const deleteDialogOpen = ref(false)
const deleteTarget = ref<GrowthCardRecord | null>(null)
const deleteSubmitting = ref(false)

const deleteMessage = computed(() => {
  const target = deleteTarget.value
  if (!target) return ''
  return `删除「${target.name}」后，来源行动仍会保留在完成记录中，可以重新补充沉淀。`
})

function openDelete(card: GrowthCardRecord): void {
  if (editSubmitting.value || deleteSubmitting.value) return
  deleteTarget.value = card
  setCardFeedback('')
  deleteDialogOpen.value = true
}

async function confirmDelete(): Promise<void> {
  const target = deleteTarget.value
  deleteTarget.value = null
  if (!target || deleteSubmitting.value) return
  deleteSubmitting.value = true
  try {
    await deleteGrowthCard(target.id)
    setCardFeedback('能力卡片已删除，来源行动已回到「待沉淀」。')
    await Promise.all([loadGrowthCards(), loadCompletedTodos()])
  } catch (err) {
    if (err instanceof ApiError && err.code === 'GROWTH_CARD_NOT_FOUND') {
      setCardFeedback('这张卡片已不存在，已为你刷新。')
      await Promise.all([loadGrowthCards(), loadCompletedTodos()])
    } else {
      setCardFeedback(toErrorMessage(err), true)
    }
  } finally {
    deleteSubmitting.value = false
  }
}

/** 历史决定：删除只作用于决定记录本身，不影响行动与能力卡片 */
const decisionFeedback = ref('')
const decisionFeedbackIsError = ref(false)
const decisionDeleteOpen = ref(false)
const decisionDeleteTarget = ref<DecisionRecord | null>(null)
const decisionDeleteSubmitting = ref(false)

function setDecisionFeedback(message: string, isError = false): void {
  decisionFeedback.value = message
  decisionFeedbackIsError.value = isError
}

const decisionDeleteMessage = computed(() => {
  const target = decisionDeleteTarget.value
  if (!target) return ''
  return `删除「${target.question}」这条决定记录后无法恢复。`
})

function openDecisionDelete(decision: DecisionRecord): void {
  if (decisionDeleteSubmitting.value) return
  decisionDeleteTarget.value = decision
  setDecisionFeedback('')
  decisionDeleteOpen.value = true
}

function cancelDecisionDelete(): void {
  decisionDeleteTarget.value = null
}

async function confirmDecisionDelete(): Promise<void> {
  const target = decisionDeleteTarget.value
  decisionDeleteTarget.value = null
  if (!target || decisionDeleteSubmitting.value) return
  decisionDeleteSubmitting.value = true
  try {
    await deleteDecision(target.id)
    decisions.value = decisions.value.filter((item) => item.id !== target.id)
    setDecisionFeedback('决定记录已删除。')
  } catch (err) {
    if (err instanceof ApiError && err.code === 'DECISION_NOT_FOUND') {
      setDecisionFeedback('这条决定记录已不存在，已为你刷新。')
      await loadDecisions()
    } else {
      setDecisionFeedback(toErrorMessage(err), true)
    }
  } finally {
    decisionDeleteSubmitting.value = false
  }
}
</script>

<template>
  <div class="growth">
    <DotCluster class="growth__dots" width="120px" height="48px" :opacity="0.15" />
    <header class="growth__header">
      <div class="growth__heading">
        <h1 class="growth__title">我的成长</h1>
        <p class="growth__subtitle">把真实完成的行动，沉淀成看得见的能力记录。</p>
      </div>
    </header>

    <!-- 概览：全部来自真实数据 -->
    <section class="stats" aria-label="成长概览">
      <div class="stat">
        <p class="stat__value">{{ growthCardsLoading ? '—' : stats.cards }}</p>
        <p class="stat__label">能力卡片</p>
      </div>
      <div class="stat">
        <p class="stat__value">{{ growthCardsLoading ? '—' : stats.proofs }}</p>
        <p class="stat__label">带证明链接</p>
      </div>
      <div class="stat">
        <p class="stat__value">{{ completedLoading ? '—' : stats.completed }}</p>
        <p class="stat__label">完成记录</p>
      </div>
    </section>

    <!-- 能力卡片：真实接口数据 -->
    <section class="section" aria-label="能力卡片">
      <h2 class="section__title">能力卡片</h2>
      <p
        v-if="cardFeedback"
        class="growth-feedback"
        :class="{ 'growth-feedback--error': cardFeedbackIsError }"
        role="status"
      >
        {{ cardFeedback }}
      </p>
      <LoadingState v-if="growthCardsLoading" text="正在读取能力卡片…" />
      <ErrorState
        v-else-if="growthCardsError"
        title="能力卡片加载失败"
        :description="growthCardsError"
        retry-text="重试"
        @retry="loadGrowthCards"
      />
      <EmptyState
        v-else-if="growthCards.length === 0"
        title="还没有能力卡片"
        description="完成一次行动并保存成果后，会沉淀成能力卡片出现在这里。"
      />
      <div v-else class="cards">
        <BaseCard v-for="card in growthCards" :key="card.id" class="card">
          <template #header>
            <div class="card__head">
              <h3 class="card__name">{{ card.name }}</h3>
              <span class="card__time">{{
                formatCompletedDate(card.completedAt) ?? '完成时间未知'
              }}</span>
            </div>
          </template>

          <dl class="fields">
            <div class="field">
              <dt class="field__label">来源项目</dt>
              <dd class="field__value field__value--source">{{ card.sourceProject }}</dd>
            </div>
            <div class="field">
              <dt class="field__label">具体成果</dt>
              <dd class="field__value">{{ card.achievement }}</dd>
            </div>
            <div class="field">
              <dt class="field__label">自评与复盘</dt>
              <dd class="field__value">{{ card.reflection }}</dd>
            </div>
            <div class="field">
              <dt class="field__label">作品 / 证明</dt>
              <dd class="field__value">
                <a
                  v-if="card.proofLink"
                  class="field__link"
                  :href="card.proofLink"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  查看证明链接
                </a>
                <span v-else class="field__muted">暂无证明链接</span>
              </dd>
            </div>
          </dl>

          <div class="card__actions">
            <BaseButton
              variant="text"
              :disabled="editSubmitting || deleteSubmitting"
              @click="openEdit(card)"
            >
              编辑
            </BaseButton>
            <BaseButton
              variant="text"
              :disabled="editSubmitting || deleteSubmitting"
              @click="openDelete(card)"
            >
              删除
            </BaseButton>
          </div>
        </BaseCard>
      </div>
    </section>

    <!-- 完成记录：来自「我的行动」中标记完成的行动；按 sourceTodoId 关联成长卡片 -->
    <section class="section" aria-label="完成记录">
      <h2 class="section__title">完成记录</h2>
      <p
        v-if="supplementFeedback"
        class="growth-feedback"
        role="status"
      >
        {{ supplementFeedback }}
      </p>
      <LoadingState v-if="completedLoading" text="正在读取完成记录…" />
      <ErrorState
        v-else-if="completedError"
        title="完成记录加载失败"
        :description="completedError"
        retry-text="重试"
        @retry="loadCompletedTodos"
      />
      <EmptyState
        v-else-if="completedTodos.length === 0"
        title="还没有完成记录"
        description="在「我的行动」里标记完成一件行动后，会出现在这里。"
      />
      <ol v-else class="timeline">
        <li v-for="todo in completedTodos" :key="todo.id" class="decision record">
          <p class="decision__time">
            {{ formatCompletedDate(todo.completedAt) ?? '完成时间未知' }}
          </p>
          <p class="decision__conclusion">{{ todo.title }}</p>
          <p v-if="todo.goal" class="decision__question">{{ todo.goal }}</p>
          <p v-if="todo.statusNote" class="decision__question">复盘：{{ todo.statusNote }}</p>
          <div class="record__meta">
            <span
              class="record__status"
              :class="
                settledTodoIds.has(todo.id)
                  ? 'record__status--settled'
                  : 'record__status--pending'
              "
            >
              {{ settledTodoIds.has(todo.id) ? '已沉淀' : '待沉淀' }}
            </span>
            <BaseButton
              v-if="!settledTodoIds.has(todo.id)"
              variant="secondary"
              :disabled="supplementSubmitting"
              @click="openSupplement(todo)"
            >
              补充沉淀
            </BaseButton>
          </div>
        </li>
      </ol>
    </section>

    <!-- 历史决定：真实接口数据，可删除单条记录 -->
    <section class="section" aria-label="历史决定">
      <h2 class="section__title">历史决定</h2>
      <p
        v-if="decisionFeedback"
        class="growth-feedback"
        :class="{ 'growth-feedback--error': decisionFeedbackIsError }"
        role="status"
      >
        {{ decisionFeedback }}
      </p>
      <LoadingState v-if="decisionsLoading" text="正在读取历史决定…" />
      <ErrorState
        v-else-if="decisionsError"
        title="历史决定加载失败"
        :description="decisionsError"
        retry-text="重试"
        @retry="loadDecisions"
      />
      <EmptyState
        v-else-if="decisions.length === 0"
        title="还没有历史决定"
        description="完成一次深度抉择后，决定记录会出现在这里。"
      />
      <ol v-else class="timeline">
        <li v-for="decision in decisions" :key="decision.id" class="decision">
          <p class="decision__time">{{ formatDecisionDate(decision.createdAt) }}</p>
          <p class="decision__conclusion">{{ decision.question }}</p>
          <p class="decision__question">{{ decision.result.tendency }}</p>
          <div class="record__meta">
            <BaseButton
              variant="text"
              :disabled="decisionDeleteSubmitting"
              @click="openDecisionDelete(decision)"
            >
              删除
            </BaseButton>
          </div>
        </li>
      </ol>
    </section>

    <GrowthCardDialog
      v-model="supplementDialogOpen"
      :source-project="supplementTarget?.title ?? ''"
      :submitting="supplementSubmitting"
      :error-message="supplementError"
      @save="saveSupplement"
      @skip="closeSupplementDialog"
    />

    <GrowthCardDialog
      v-model="editDialogOpen"
      mode="edit"
      :source-project="editTarget?.sourceProject ?? ''"
      :initial-value="editInitialValue"
      :submitting="editSubmitting"
      :error-message="editError"
      @save="saveEdit"
    />

    <ConfirmDialog
      v-model="deleteDialogOpen"
      title="删除这张能力卡片？"
      :message="deleteMessage"
      confirm-text="删除"
      @confirm="confirmDelete"
    />

    <ConfirmDialog
      v-model="decisionDeleteOpen"
      title="删除这条决定记录？"
      :message="decisionDeleteMessage"
      confirm-text="删除"
      @confirm="confirmDecisionDelete"
      @cancel="cancelDecisionDelete"
    />
  </div>
</template>

<style scoped>
.growth {
  position: relative;
  display: grid;
  gap: var(--space-8);
  align-content: start;
}

/* 页头波点：落在页面顶部留白，避开右上角徽标 */
.growth__dots {
  top: calc(-1 * var(--space-12));
}

.growth__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.growth__heading {
  display: grid;
  gap: var(--space-2);
}

.growth__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  color: var(--color-primary);
}

.growth__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

/* 概览 */
.stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
}

.stat {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-6);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-card);
}

.stat__value {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  line-height: var(--leading-heading);
  color: var(--color-primary);
}

.stat__label {
  margin: 0;
  font-size: var(--text-caption);
  line-height: var(--leading-caption);
  color: var(--color-text-muted);
}

/* 分区标题 */
.section {
  display: grid;
  gap: var(--space-4);
}

.section__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  color: var(--color-primary);
}

.section__head {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

/* 能力卡片网格 */
.cards {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
  gap: var(--space-4);
  align-items: start;
}

.card__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-3);
}

.card__name {
  margin: 0;
  font-size: var(--text-card-title);
  line-height: var(--leading-card-title);
  color: var(--color-primary);
}

.card__time {
  flex-shrink: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  font-variant-numeric: tabular-nums;
}

/* 卡片字段 */
.fields {
  display: grid;
  gap: var(--space-3);
  margin: 0;
}

.field {
  display: grid;
  gap: var(--space-1);
}

.field__label {
  font-size: var(--text-caption);
  letter-spacing: 1px;
  color: var(--color-text-muted);
}

.field__value {
  margin: 0;
  font-size: var(--text-ui);
  line-height: var(--leading-body);
  color: var(--color-text);
}

/* 来源项目：用浅杏底突出，保证来源一眼可见 */
.field__value--source {
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
  color: var(--color-primary);
}

.field__link {
  color: var(--color-accent-text);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.field__link:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

.field__muted {
  color: var(--color-text-muted);
}

/* 能力卡片：编辑与删除入口 */
.card__actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-2);
  margin-top: var(--space-4);
}

/* 时间线：完成记录 */
.timeline {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--space-4);
}

.decision {
  padding-left: var(--space-4);
  border-left: 2px solid var(--color-border);
}

.decision__time {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-accent-text);
  font-variant-numeric: tabular-nums;
}

.decision__question {
  margin: var(--space-1) 0 0;
  font-size: var(--text-ui);
  line-height: var(--leading-ui);
  color: var(--color-text-muted);
}

.decision__conclusion {
  margin: var(--space-2) 0 0;
  font-size: var(--text-body);
  line-height: var(--leading-body);
  color: var(--color-primary);
}

/* 完成记录：沉淀状态与补充入口 */
.record__meta {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  margin-top: var(--space-3);
}

.record__status {
  font-size: var(--text-caption);
  letter-spacing: 1px;
}

.record__status--settled {
  color: var(--color-accent-text);
}

.record__status--pending {
  color: var(--color-terracotta-text);
}

.growth-feedback {
  margin: 0;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-accent);
  border-radius: var(--radius-input);
  background-color: var(--color-surface);
  color: var(--color-accent-text);
  font-size: var(--text-caption);
  line-height: 1.6;
}

.growth-feedback--error {
  border-color: var(--color-terracotta);
  color: var(--color-terracotta-text);
}

@media (max-width: 860px) {
  .growth__header {
    flex-direction: column;
  }

  .stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 640px) {
  .stats {
    grid-template-columns: 1fr;
  }

  .cards {
    grid-template-columns: 1fr;
  }
}
</style>
