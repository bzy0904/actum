<script setup lang="ts">
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import type { ComponentPublicInstance } from 'vue'
import { useRouter } from 'vue-router'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import BaseInput from '../components/base/BaseInput.vue'
import BaseTextarea from '../components/base/BaseTextarea.vue'
import ConfirmDialog from '../components/base/ConfirmDialog.vue'
import EmptyState from '../components/base/EmptyState.vue'
import ErrorState from '../components/base/ErrorState.vue'
import GrowthCardDialog from '../components/base/GrowthCardDialog.vue'
import LoadingState from '../components/base/LoadingState.vue'
import StatusBadge from '../components/base/StatusBadge.vue'
import DotCluster from '../components/decor/DotCluster.vue'
import { createGrowthCard } from '../api/growthCards'
import { ApiError, toErrorMessage } from '../api/http'
import { isVersionConflict, useTodoStore } from '../composables/useTodoStore'
import { useAuth } from '../composables/useAuth'
import type { GrowthCardFormValue } from '../types/growth'
import type { TodoItem, TodoStatus } from '../types/todo'

const router = useRouter()
const {
  todos,
  loading,
  error,
  loadTodos,
  deleteTodo: removeTodo,
  updateTodo,
  changeStatus,
  progressByTodo,
  progressStateByTodo,
  loadProgress,
  addProgress,
} = useTodoStore()

onMounted(() => {
  void loadTodos()
})

const pendingId = ref<string | null>(null)
const actionError = ref('')

/** 需要填写说明的状态转换（完成改为走成果沉淀弹窗） */
type NoteKind = 'pause' | 'drop'

interface NoteMeta {
  target: TodoStatus
  label: string
  saveLabel: string
  title: string
  hint: string
  placeholder: string
  required: boolean
}

const noteMetaMap: Record<NoteKind, NoteMeta> = {
  pause: {
    target: 'paused',
    label: '暂停',
    saveLabel: '确认暂停',
    title: '暂停这件行动',
    hint: '暂停不是失败，写清原因，方便之后接着做。',
    placeholder: '例如：这周课业比较集中，想先停一周再继续。',
    required: true,
  },
  drop: {
    target: 'dropped',
    label: '放弃',
    saveLabel: '确认放弃',
    title: '放下这件行动',
    hint: '放下也是一次选择，写清原因即可，不必描述成失败。',
    placeholder: '例如：目标已经变化，这件事暂时不再需要。',
    required: true,
  },
}

/** 每种状态提供一个主推进动作；需要说明的动作先展开输入区 */
const nextActionMap: Partial<
  Record<TodoStatus, { label: string; target: TodoStatus; note?: NoteKind }>
> = {
  todo: { label: '开始', target: 'doing' },
  doing: { label: '标记完成', target: 'done' },
  paused: { label: '恢复进行', target: 'doing' },
  done: { label: '重新打开', target: 'todo' },
  dropped: { label: '重新开始', target: 'todo' },
}

/** 按状态机允许的目标状态提供说明入口；已完成 / 已放弃只能先恢复 */
const noteKindsByStatus: Record<TodoStatus, NoteKind[]> = {
  todo: ['pause', 'drop'],
  doing: ['pause', 'drop'],
  paused: ['drop'],
  done: [],
  dropped: [],
}

/** 可标记完成的状态；完成必须经过成果沉淀弹窗 */
function canComplete(status: TodoStatus): boolean {
  return status === 'todo' || status === 'doing' || status === 'paused'
}

const noteDraft = ref<{ todoId: string; kind: NoteKind } | null>(null)
const noteText = ref('')
const noteError = ref('')
const noteSubmitting = ref(false)
const noteInput = ref<ComponentPublicInstance | null>(null)

function setNoteInput(el: Element | ComponentPublicInstance | null): void {
  noteInput.value = el as ComponentPublicInstance | null
}

function isNoteOpen(todoId: string): boolean {
  return noteDraft.value?.todoId === todoId
}

function openNote(todoId: string, kind: NoteKind): void {
  if (noteSubmitting.value || editSubmitting.value) return
  if (noteDraft.value?.todoId === todoId && noteDraft.value.kind === kind) {
    closeNote()
    return
  }
  noteDraft.value = { todoId, kind }
  noteText.value = ''
  noteError.value = ''
  actionError.value = ''
  void nextTick(() => {
    const el = noteInput.value?.$el as HTMLElement | undefined
    el?.querySelector('textarea')?.focus()
  })
}

function closeNote(): void {
  if (noteSubmitting.value) return
  noteDraft.value = null
  noteText.value = ''
  noteError.value = ''
}

/** 版本冲突或状态已变化时，关闭输入区并刷新列表 */
async function refreshAfterConflict(message: string): Promise<void> {
  actionError.value = message
  noteDraft.value = null
  noteText.value = ''
  await loadTodos()
}

async function submitNote(): Promise<void> {
  const draft = noteDraft.value
  if (!draft || noteSubmitting.value) return
  const meta = noteMetaMap[draft.kind]
  const text = noteText.value.trim()
  if (meta.required && !text) {
    noteError.value = `请填写${meta.label}原因`
    return
  }
  noteSubmitting.value = true
  noteError.value = ''
  try {
    await changeStatus(draft.todoId, meta.target, text || undefined)
    noteDraft.value = null
    noteText.value = ''
  } catch (err) {
    if (isVersionConflict(err)) {
      await refreshAfterConflict('这个任务刚被其他窗口改过，已为你刷新列表。')
    } else if (err instanceof ApiError && err.code === 'INVALID_STATE_TRANSITION') {
      await refreshAfterConflict('任务状态已经变化，已为你刷新列表。')
    } else {
      noteError.value = toErrorMessage(err)
    }
  } finally {
    noteSubmitting.value = false
  }
}

/** 成果沉淀弹窗状态 */
const growthDialogOpen = ref(false)
const growthTarget = ref<TodoItem | null>(null)
const growthSubmitting = ref(false)
const growthError = ref('')
const feedback = ref<{ tone: 'success' | 'warning'; text: string } | null>(null)

function openGrowthDialog(todo: TodoItem): void {
  if (growthSubmitting.value || noteSubmitting.value || pendingId.value || editSubmitting.value) return
  if (!canComplete(todo.status)) return
  growthTarget.value = todo
  growthError.value = ''
  actionError.value = ''
  feedback.value = null
  growthDialogOpen.value = true
}

/** 完成失败时统一处理版本冲突与状态变化；返回 true 表示已关闭弹窗并刷新 */
async function handleCompleteError(err: unknown): Promise<boolean> {
  if (isVersionConflict(err)) {
    growthDialogOpen.value = false
    growthTarget.value = null
    await refreshAfterConflict('这个任务刚被其他窗口改过，已为你刷新列表。')
    return true
  }
  if (
    err instanceof ApiError &&
    (err.code === 'INVALID_STATE_TRANSITION' || err.code === 'TODO_NOT_FOUND')
  ) {
    growthDialogOpen.value = false
    growthTarget.value = null
    await refreshAfterConflict('任务状态已经变化，已为你刷新列表。')
    return true
  }
  return false
}

/** 保存并完成：先更新行动状态，成功后才创建成长卡片 */
async function saveGrowthCard(value: GrowthCardFormValue): Promise<void> {
  const target = growthTarget.value
  if (!target || growthSubmitting.value) return
  growthSubmitting.value = true
  growthError.value = ''
  feedback.value = null

  let updated: TodoItem | null = null
  try {
    updated = await changeStatus(target.id, 'done')
  } catch (err) {
    if (!(await handleCompleteError(err))) {
      growthError.value = toErrorMessage(err)
    }
    growthSubmitting.value = false
    return
  }
  if (!updated) {
    growthError.value = '这项行动已不在列表中，请关闭弹窗后刷新重试。'
    growthSubmitting.value = false
    return
  }

  try {
    await createGrowthCard({
      sourceTodoId: target.id,
      name: value.name,
      achievement: value.achievement,
      reflection: value.reflection,
    })
    growthDialogOpen.value = false
    growthTarget.value = null
    feedback.value = { tone: 'success', text: '行动已完成，成长卡片已保存。' }
  } catch {
    // 行动已完成、卡片未保存：不能当作整体成功
    growthDialogOpen.value = false
    growthTarget.value = null
    feedback.value = {
      tone: 'warning',
      text: '行动已完成，但成果沉淀未保存，可在我的成长中补充。',
    }
  } finally {
    growthSubmitting.value = false
  }
}

/** 暂时跳过：只完成行动，不创建成长卡片 */
async function skipGrowthCard(): Promise<void> {
  const target = growthTarget.value
  if (!target || growthSubmitting.value) return
  growthSubmitting.value = true
  growthError.value = ''
  feedback.value = null
  try {
    const updated = await changeStatus(target.id, 'done')
    if (!updated) {
      growthError.value = '这项行动已不在列表中，请关闭弹窗后刷新重试。'
      return
    }
    growthDialogOpen.value = false
    growthTarget.value = null
    feedback.value = {
      tone: 'success',
      text: '行动已完成。之后可在「我的成长」里补充沉淀。',
    }
  } catch (err) {
    if (!(await handleCompleteError(err))) {
      growthError.value = toErrorMessage(err)
    }
  } finally {
    growthSubmitting.value = false
  }
}

/**
 * 编辑行动基本字段：只修改标题、目标、下一步和截止日期。
 * 状态、阶段目标与复盘仍使用原有入口，保存沿用 If-Match 乐观锁。
 */
const editTargetId = ref<string | null>(null)
const editSubmitting = ref(false)
const editError = ref('')
const editForm = ref({ title: '', goal: '', nextAction: '', dueDate: '' })
let editVersion = 0
let editGeneration = 0

function resetEditor(): void {
  editGeneration += 1
  editTargetId.value = null
  editSubmitting.value = false
  editError.value = ''
  editForm.value = { title: '', goal: '', nextAction: '', dueDate: '' }
  feedback.value = null
}

watch(() => useAuth().user.value?.id, resetEditor, { flush: 'sync' })
onUnmounted(resetEditor)

function isEditOpen(todoId: string): boolean {
  return editTargetId.value === todoId
}

function openEdit(todo: TodoItem): void {
  if (editSubmitting.value || deleteSubmitting.value || deleteDialogOpen.value || pendingId.value || noteSubmitting.value || growthSubmitting.value || growthDialogOpen.value) {
    return
  }
  if (isEditOpen(todo.id)) {
    closeEdit()
    return
  }
  editTargetId.value = todo.id
  editVersion = todo.version ?? 0
  editForm.value = {
    title: todo.title,
    goal: todo.goal,
    nextAction: todo.nextAction,
    dueDate: todo.dueDateRaw ?? '',
  }
  editError.value = ''
  actionError.value = ''
  feedback.value = null
  noteDraft.value = null
  noteText.value = ''
}

function closeEdit(): void {
  if (editSubmitting.value) return
  resetEditor()
}

async function submitEdit(todo: TodoItem): Promise<void> {
  if (!isEditOpen(todo.id) || editSubmitting.value) return
  const title = editForm.value.title.trim()
  const goal = editForm.value.goal.trim()
  const nextAction = editForm.value.nextAction.trim()
  if (!title || !goal || !nextAction) {
    editError.value = '请填写标题、目标和下一步。'
    return
  }
  if (title.length > 80 || goal.length > 500 || nextAction.length > 200) {
    editError.value = '标题最多 80 字，目标最多 500 字，下一步最多 200 字。'
    return
  }

  editSubmitting.value = true
  const generation = editGeneration
  editError.value = ''
  feedback.value = null
  try {
    await updateTodo(todo.id, {
      title,
      goal,
      nextAction,
      dueDate: editForm.value.dueDate || null,
    }, editVersion)
    if (generation !== editGeneration) return
    editTargetId.value = null
    editForm.value = { title: '', goal: '', nextAction: '', dueDate: '' }
    feedback.value = { tone: 'success', text: '行动已更新。' }
  } catch (err) {
    if (generation !== editGeneration) return
    if (isVersionConflict(err)) {
      editError.value = '这条行动已被其他操作修改。你的输入已保留，请取消编辑并刷新列表后重新编辑。'
    } else if (err instanceof ApiError && err.code === 'TODO_NOT_FOUND') {
      editError.value = '这条行动已不存在或无法访问。你的输入已保留，请取消编辑后刷新列表。'
    } else {
      // 校验或服务端失败时保留表单和列表原记录，便于修正后重试
      editError.value = toErrorMessage(err)
    }
  } finally {
    if (generation === editGeneration) editSubmitting.value = false
  }
}

/**
 * 删除行动：二次确认后才请求后端。
 * 失败时保留原记录并提示；404 视为已被删除，刷新列表。
 */
const deleteDialogOpen = ref(false)
const deleteTarget = ref<TodoItem | null>(null)
const deleteSubmitting = ref(false)

const deleteMessage = computed(() => {
  const target = deleteTarget.value
  if (!target) return ''
  return `删除「${target.title}」后无法恢复；如果它已沉淀为成长卡片，需要先单独删除卡片。`
})

function openDelete(todo: TodoItem): void {
  if (
    editSubmitting.value ||
    deleteSubmitting.value ||
    pendingId.value ||
    noteSubmitting.value ||
    growthSubmitting.value
  ) {
    return
  }
  deleteTarget.value = todo
  actionError.value = ''
  feedback.value = null
  deleteDialogOpen.value = true
}

function cancelDelete(): void {
  deleteTarget.value = null
}

async function confirmDelete(): Promise<void> {
  const target = deleteTarget.value
  deleteTarget.value = null
  if (!target || deleteSubmitting.value) return
  deleteSubmitting.value = true
  actionError.value = ''
  feedback.value = null
  try {
    await removeTodo(target.id)
    if (noteDraft.value?.todoId === target.id) closeNote()
    if (editTargetId.value === target.id) {
      editTargetId.value = null
      editError.value = ''
    }
    if (expandedId.value === target.id) expandedId.value = null
    feedback.value = { tone: 'success', text: '行动已删除。' }
  } catch (err) {
    if (err instanceof ApiError && err.code === 'TODO_NOT_FOUND') {
      await loadTodos()
      actionError.value = '这条行动已不存在，已为你刷新列表。'
    } else {
      actionError.value = toErrorMessage(err)
    }
  } finally {
    deleteSubmitting.value = false
  }
}

async function applyNextAction(todo: TodoItem) {
  const action = nextActionMap[todo.status]
  if (!action || pendingId.value || noteSubmitting.value || growthSubmitting.value || editSubmitting.value) return
  if (action.target === 'done') {
    openGrowthDialog(todo)
    return
  }
  if (action.note) {
    openNote(todo.id, action.note)
    return
  }
  pendingId.value = todo.id
  actionError.value = ''
  try {
    await changeStatus(todo.id, action.target)
  } catch (err) {
    if (isVersionConflict(err)) {
      actionError.value = '这个任务刚被其他窗口改过，已为你刷新列表。'
      await loadTodos()
    } else {
      actionError.value = toErrorMessage(err)
    }
  } finally {
    pendingId.value = null
  }
}

function goHome() {
  router.push({ name: 'home' })
}

type FilterValue = 'unfinished' | 'all' | TodoStatus

const statusLabels: Record<TodoStatus, string> = {
  todo: '待开始',
  doing: '进行中',
  done: '已完成',
  paused: '已暂停',
  dropped: '已放弃',
}

/** 列表排序的状态优先级：进行中 → 待开始 → 已暂停 → 已完成 → 已放弃 */
const statusOrder: Record<TodoStatus, number> = {
  doing: 0,
  todo: 1,
  paused: 2,
  done: 3,
  dropped: 4,
}

const statusFilters: TodoStatus[] = ['todo', 'doing', 'done', 'paused', 'dropped']

const activeFilter = ref<FilterValue>('unfinished')

const stats = computed(() => ({
  total: todos.value.length,
  doing: todos.value.filter((todo) => todo.status === 'doing').length,
  done: todos.value.filter((todo) => todo.status === 'done').length,
}))

const filterOptions = computed<{ value: FilterValue; label: string; count: number }[]>(() => [
  {
    value: 'unfinished',
    label: '未完成',
    count: todos.value.filter((todo) => todo.status !== 'done' && todo.status !== 'dropped')
      .length,
  },
  { value: 'all', label: '全部', count: todos.value.length },
  ...statusFilters.map((status) => ({
    value: status,
    label: statusLabels[status],
    count: todos.value.filter((todo) => todo.status === status).length,
  })),
])

/**
 * 把“11 月 28 日”这类展示日期解析成可比较的数值（月 * 100 + 日）。
 * 数据都使用同年固定日期，因此可以只比较月日；无法解析时返回 null。
 */
function parseDueDate(dueDate: string | null): number | null {
  if (!dueDate) return null
  const matched = dueDate.match(/(\d{1,2})\s*月\s*(\d{1,2})\s*日/)
  if (!matched) return null
  return Number(matched[1]) * 100 + Number(matched[2])
}

/** 按状态优先级排序；同状态内有截止日期的按日期由近到远，无日期的排后 */
const sortedTodos = computed(() =>
  [...todos.value].sort((a, b) => {
    const statusDiff = statusOrder[a.status] - statusOrder[b.status]
    if (statusDiff !== 0) return statusDiff

    const dateA = parseDueDate(a.dueDate)
    const dateB = parseDueDate(b.dueDate)
    if (dateA === null && dateB === null) return a.id.localeCompare(b.id)
    if (dateA === null) return 1
    if (dateB === null) return -1
    if (dateA !== dateB) return dateA - dateB
    return a.id.localeCompare(b.id)
  }),
)

const visibleTodos = computed(() => {
  if (activeFilter.value === 'all') return sortedTodos.value
  if (activeFilter.value === 'unfinished') {
    return sortedTodos.value.filter(
      (todo) => todo.status !== 'done' && todo.status !== 'dropped',
    )
  }
  return sortedTodos.value.filter((todo) => todo.status === activeFilter.value)
})

function progressPercent(item: TodoItem): number {
  if (!item.stageGoal || item.stageGoal.total <= 0) return 0
  return Math.round((item.stageGoal.completed / item.stageGoal.total) * 100)
}

/** 当前展开「进展与复盘」的卡片 id；同一时间只允许一张展开，仅页面内暂存，不做持久化 */
const expandedId = ref<string | null>(null)

function isExpanded(id: string): boolean {
  return expandedId.value === id
}

function toggleExpanded(id: string): void {
  if (expandedId.value === id) {
    expandedId.value = null
    resetProgressForm()
    return
  }
  expandedId.value = id
  resetProgressForm()
  const state = progressStateByTodo.value[id]
  if (!state?.loaded && !state?.loading) {
    void loadProgress(id)
  }
}

interface ProgressForm {
  summary: string
  obstacle: string
  nextStep: string
}

const progressForm = ref<ProgressForm>({ summary: '', obstacle: '', nextStep: '' })
const progressError = ref('')
const progressSubmitting = ref(false)
let progressKey: string | null = null
let progressKeySignature = ''

function clearProgressDraft(): void {
  progressForm.value = { summary: '', obstacle: '', nextStep: '' }
  progressKey = null
  progressKeySignature = ''
}

function resetProgressForm(): void {
  clearProgressDraft()
  progressError.value = ''
}

function canAddProgress(status: TodoStatus): boolean {
  return status === 'todo' || status === 'doing' || status === 'paused'
}

function progressEntries(todoId: string) {
  return progressByTodo.value[todoId] ?? []
}

function progressState(todoId: string) {
  return (
    progressStateByTodo.value[todoId] ?? { loading: false, loaded: false, error: null }
  )
}

async function submitProgress(todo: TodoItem): Promise<void> {
  if (progressSubmitting.value) return
  const summary = progressForm.value.summary.trim()
  const obstacle = progressForm.value.obstacle.trim()
  const nextStep = progressForm.value.nextStep.trim()

  if (!summary) {
    progressError.value = '请写下这一步做了什么。'
    return
  }
  if (summary.length > 500) {
    progressError.value = '进展内容不能超过 500 字。'
    return
  }
  if (obstacle.length > 500) {
    progressError.value = '阻碍不能超过 500 字。'
    return
  }
  if (nextStep.length > 200) {
    progressError.value = '下一步不能超过 200 字。'
    return
  }

  // 内容变化时更换幂等键；网络失败重试沿用原键，避免重复记录
  const signature = JSON.stringify({ summary, obstacle, nextStep })
  if (!progressKey || progressKeySignature !== signature) {
    progressKey = crypto.randomUUID()
    progressKeySignature = signature
  }

  progressSubmitting.value = true
  progressError.value = ''
  actionError.value = ''
  try {
    await addProgress(todo.id, { summary, obstacle, nextStep }, progressKey)
    resetProgressForm()
  } catch (err) {
    if (err instanceof ApiError && err.code === 'IDEMPOTENCY_CONFLICT') {
      progressKey = null
      progressKeySignature = ''
      progressError.value = '这次提交与之前的记录不一致，已刷新进展，请确认后再填写。'
      await loadProgress(todo.id)
    } else if (
      isVersionConflict(err) ||
      (err instanceof ApiError &&
        (err.code === 'INVALID_STATE_TRANSITION' || err.code === 'TODO_NOT_FOUND'))
    ) {
      clearProgressDraft()
      progressError.value = ''
      actionError.value = '这个任务状态已经变化，已为你刷新列表。'
      await loadTodos()
      await loadProgress(todo.id)
    } else {
      progressError.value = toErrorMessage(err)
    }
  } finally {
    progressSubmitting.value = false
  }
}

/** 状态说明的标题：仅已完成 / 已暂停 / 已放弃才有说明文案 */
function statusNoteLabel(status: TodoStatus): string | null {
  switch (status) {
    case 'done':
      return '完成复盘'
    case 'paused':
      return '暂停原因'
    case 'dropped':
      return '放弃原因'
    default:
      return null
  }
}
</script>

<template>
  <div class="actions">
    <DotCluster class="actions__dots" width="120px" height="48px" :opacity="0.15" />
    <header class="actions__header">
      <div class="actions__heading">
        <h1 class="actions__title">我的行动</h1>
        <p class="actions__subtitle">把想法变成一步步可以完成的行动。</p>
      </div>
    </header>

    <!-- 统计概览：按当前会话返回的待办计算 -->
    <section class="stats" aria-label="待办概览">
      <div class="stat">
        <p class="stat__value">{{ stats.total }}</p>
        <p class="stat__label">待办总数</p>
      </div>
      <div class="stat">
        <p class="stat__value">{{ stats.doing }}</p>
        <p class="stat__label">进行中</p>
      </div>
      <div class="stat">
        <p class="stat__value">{{ stats.done }}</p>
        <p class="stat__label">已完成</p>
      </div>
    </section>

    <!-- 状态筛选 -->
    <section class="filters" role="group" aria-label="按状态筛选待办">
      <button
        v-for="option in filterOptions"
        :key="option.value"
        type="button"
        class="filter"
        :class="{ 'filter--active': activeFilter === option.value }"
        :aria-pressed="activeFilter === option.value"
        @click="activeFilter = option.value"
      >
        <span class="filter__label">{{ option.label }}</span>
        <span class="filter__count">{{ option.count }}</span>
      </button>
    </section>

    <!-- 待办列表 -->
    <section class="list" aria-label="待办列表">
      <LoadingState v-if="loading && todos.length === 0" text="正在读取你的行动…" />
      <ErrorState
        v-else-if="error && todos.length === 0"
        title="没能读取你的行动"
        :description="error"
        @retry="loadTodos"
      />
      <EmptyState
        v-else-if="todos.length === 0"
        title="还没有记录的行动"
        description="完成一次冲动拦截或深度思考后，从那里加入的行动会出现在这里。"
      >
        <BaseButton variant="primary" @click="goHome">去首页开始</BaseButton>
      </EmptyState>
      <template v-else>
        <p v-if="actionError" class="action-error" role="alert">{{ actionError }}</p>
        <p
          v-if="feedback"
          class="action-feedback"
          :class="`action-feedback--${feedback.tone}`"
          role="status"
        >
          {{ feedback.text }}
        </p>
        <BaseCard
          v-for="todo in visibleTodos"
          :key="todo.id"
          class="todo"
          :class="`todo--${todo.status}`"
        >
        <template #header>
          <div class="todo__head">
            <h2 class="todo__title">{{ todo.title }}</h2>
            <StatusBadge :status="todo.status" />
          </div>
        </template>

        <p class="todo__due">
          <template v-if="todo.dueDate">截止日期：{{ todo.dueDate }}</template>
          <template v-else>暂无截止日期</template>
        </p>

        <p class="todo__goal">{{ todo.goal }}</p>

        <div class="todo__next">
          <span class="todo__next-label">下一步</span>
          <p class="todo__next-text">{{ todo.nextAction }}</p>
        </div>

        <div v-if="todo.stageGoal" class="progress">
          <div class="progress__head">
            <span class="progress__label">{{ todo.stageGoal.label }}</span>
            <span class="progress__value">
              {{ todo.stageGoal.completed }} / {{ todo.stageGoal.total }}
            </span>
          </div>
          <div
            class="progress__track"
            role="progressbar"
            :aria-label="`${todo.stageGoal.label}进度`"
            :aria-valuenow="todo.stageGoal.completed"
            aria-valuemin="0"
            :aria-valuemax="todo.stageGoal.total"
          >
            <div class="progress__fill" :style="{ width: `${progressPercent(todo)}%` }"></div>
          </div>
        </div>

        <div v-if="isExpanded(todo.id)" :id="`todo-details-${todo.id}`" class="todo__details">
          <div v-if="todo.statusNote" class="note">
            <p class="note__label">{{ statusNoteLabel(todo.status) }}</p>
            <p class="note__text">{{ todo.statusNote }}</p>
          </div>

          <div class="timeline">
            <p class="timeline__title">进展记录</p>
            <p v-if="progressState(todo.id).loading" class="timeline__empty">正在读取进展…</p>
            <div
              v-else-if="progressState(todo.id).error"
              class="timeline__failure"
              role="alert"
            >
              <p class="timeline__empty">
                进展没有读取成功：{{ progressState(todo.id).error }}
              </p>
              <BaseButton variant="text" @click="loadProgress(todo.id)">重试</BaseButton>
            </div>
            <ul v-else-if="progressEntries(todo.id).length" class="timeline__list">
              <li
                v-for="entry in progressEntries(todo.id)"
                :key="entry.id"
                class="timeline__item"
              >
                <p class="timeline__date">{{ entry.date }}</p>
                <p class="timeline__summary">{{ entry.summary }}</p>
                <p v-if="entry.obstacle" class="timeline__meta">
                  <span class="timeline__meta-label">阻碍</span>
                  {{ entry.obstacle }}
                </p>
                <p v-if="entry.nextStep" class="timeline__meta">
                  <span class="timeline__meta-label">下一步</span>
                  {{ entry.nextStep }}
                </p>
              </li>
            </ul>
            <p v-else class="timeline__empty">
              还没有进展记录，记录第一步后会显示在这里。
            </p>
          </div>

          <form
            v-if="canAddProgress(todo.status)"
            class="progress-form"
            @submit.prevent="submitProgress(todo)"
          >
            <p class="progress-form__title">记录进展</p>
            <BaseTextarea
              v-model="progressForm.summary"
              label="这一步做了什么"
              hint="必填，最多 500 字。"
              placeholder="例如：完成了第一章的三条笔记。"
              :rows="2"
              :maxlength="500"
              :disabled="progressSubmitting"
            />
            <p class="progress-form__count">{{ progressForm.summary.length }} / 500</p>
            <BaseTextarea
              v-model="progressForm.obstacle"
              label="遇到的阻碍（选填）"
              placeholder="例如：晚上容易分心。"
              :rows="2"
              :maxlength="500"
              :disabled="progressSubmitting"
            />
            <BaseInput
              v-model="progressForm.nextStep"
              label="下一步（选填）"
              placeholder="例如：明天补第二章。"
              :disabled="progressSubmitting"
            />
            <p v-if="progressError" class="progress-form__error" role="alert">
              {{ progressError }}
            </p>
            <div class="progress-form__actions">
              <BaseButton type="submit" variant="primary" :disabled="progressSubmitting">
                {{ progressSubmitting ? '保存中…' : '保存进展' }}
              </BaseButton>
              <BaseButton
                variant="text"
                :disabled="progressSubmitting"
                @click="clearProgressDraft"
              >
                清空
              </BaseButton>
            </div>
          </form>
          <p v-else class="timeline__empty">这项行动已结束，不再新增进展。</p>
        </div>

        <template #footer>
          <div class="todo__footer">
            <button
              type="button"
              class="todo__toggle"
              :aria-expanded="isExpanded(todo.id)"
              :aria-controls="`todo-details-${todo.id}`"
              @click="toggleExpanded(todo.id)"
            >
              {{ isExpanded(todo.id) ? '收起进展与复盘' : '进展与复盘' }}
            </button>
            <BaseButton
              v-if="nextActionMap[todo.status]"
              variant="secondary"
              :disabled="pendingId === todo.id || noteSubmitting || editSubmitting"
              @click="applyNextAction(todo)"
            >
              {{ pendingId === todo.id ? '处理中…' : nextActionMap[todo.status]?.label }}
            </BaseButton>
            <button
              type="button"
              class="todo__edit"
              :aria-expanded="isEditOpen(todo.id)"
              :aria-controls="`todo-edit-${todo.id}`"
              :disabled="
                editSubmitting || deleteSubmitting || pendingId === todo.id || noteSubmitting || growthSubmitting
              "
              @click="openEdit(todo)"
            >
              {{ isEditOpen(todo.id) ? '收起编辑' : '编辑' }}
            </button>
            <button
              type="button"
              class="todo__delete"
              :disabled="
                deleteSubmitting ||
                editSubmitting ||
                pendingId === todo.id ||
                noteSubmitting ||
                growthSubmitting
              "
              @click="openDelete(todo)"
            >
              删除
            </button>
          </div>

          <div
            v-if="noteKindsByStatus[todo.status].length"
            class="todo__more"
            role="group"
            :aria-label="`${todo.title}的更多操作`"
          >
            <button
              v-if="canComplete(todo.status)"
              type="button"
              class="todo__more-btn"
              :disabled="noteSubmitting || pendingId === todo.id || growthSubmitting || editSubmitting"
              @click="openGrowthDialog(todo)"
            >
              完成
            </button>
            <button
              v-for="kind in noteKindsByStatus[todo.status]"
              :key="kind"
              type="button"
              class="todo__more-btn"
              :class="{
                'todo__more-btn--active': isNoteOpen(todo.id) && noteDraft?.kind === kind,
              }"
              :aria-expanded="isNoteOpen(todo.id) && noteDraft?.kind === kind"
              :disabled="noteSubmitting || pendingId === todo.id || editSubmitting"
              @click="openNote(todo.id, kind)"
            >
              {{ noteMetaMap[kind].label }}
            </button>
          </div>

          <form
            v-if="isNoteOpen(todo.id) && noteDraft"
            class="note-form"
            @submit.prevent="submitNote"
          >
            <BaseTextarea
              :ref="setNoteInput"
              v-model="noteText"
              :label="noteMetaMap[noteDraft.kind].title"
              :hint="noteMetaMap[noteDraft.kind].hint"
              :error="noteError || undefined"
              :placeholder="noteMetaMap[noteDraft.kind].placeholder"
              :rows="3"
              :maxlength="1000"
              :disabled="noteSubmitting"
            />
            <p class="note-form__count">{{ noteText.length }} / 1000</p>
            <div class="note-form__actions">
              <BaseButton type="submit" variant="primary" :disabled="noteSubmitting">
                {{ noteSubmitting ? '保存中…' : noteMetaMap[noteDraft.kind].saveLabel }}
              </BaseButton>
              <BaseButton variant="text" :disabled="noteSubmitting" @click="closeNote">
                取消
              </BaseButton>
            </div>
          </form>
          <form
            v-if="isEditOpen(todo.id)"
            :id="`todo-edit-${todo.id}`"
            class="edit-form"
            @submit.prevent="submitEdit(todo)"
          >
            <BaseInput
              v-model="editForm.title"
              label="行动标题"
              hint="必填，最多 80 字。"
              :disabled="editSubmitting"
            />
            <BaseTextarea
              v-model="editForm.goal"
              label="目标"
              hint="必填，最多 500 字。"
              :rows="3"
              :maxlength="500"
              :disabled="editSubmitting"
            />
            <BaseTextarea
              v-model="editForm.nextAction"
              label="最小下一步"
              hint="必填，最多 200 字。"
              :rows="2"
              :maxlength="200"
              :disabled="editSubmitting"
            />
            <BaseInput
              v-model="editForm.dueDate"
              type="date"
              label="截止日期（选填）"
              :disabled="editSubmitting"
            />
            <p v-if="editError" class="edit-form__error" role="alert">{{ editError }}</p>
            <div class="edit-form__actions">
              <BaseButton type="submit" variant="primary" :disabled="editSubmitting">
                {{ editSubmitting ? '保存中…' : '保存修改' }}
              </BaseButton>
              <BaseButton variant="text" :disabled="editSubmitting" @click="closeEdit">
                取消
              </BaseButton>
            </div>
          </form>
        </template>
        </BaseCard>
        <EmptyState
          v-if="visibleTodos.length === 0"
          title="该状态下暂无行动"
          description="换个筛选条件看看，或去首页开始一件新的事。"
        />
      </template>
    </section>

    <GrowthCardDialog
      v-model="growthDialogOpen"
      :source-project="growthTarget?.title ?? ''"
      :submitting="growthSubmitting"
      :error-message="growthError"
      @save="saveGrowthCard"
      @skip="skipGrowthCard"
    />

    <ConfirmDialog
      v-model="deleteDialogOpen"
      title="删除这条行动？"
      :message="deleteMessage"
      confirm-text="删除"
      @confirm="confirmDelete"
      @cancel="cancelDelete"
    />
  </div>
</template>

<style scoped>
.actions {
  position: relative;
  display: grid;
  gap: var(--space-8);
  align-content: start;
}

/* 页头波点：落在页面顶部留白，避开右上角徽标 */
.actions__dots {
  top: calc(-1 * var(--space-12));
}

.actions__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.actions__heading {
  display: grid;
  gap: var(--space-2);
}

.actions__title {
  margin: 0;
  font-family: var(--font-serif-cn);
  font-size: var(--text-heading);
  color: var(--color-primary);
}

.actions__subtitle {
  margin: 0;
  color: var(--color-text-muted);
  line-height: var(--leading-body);
}

/* 统计概览 */
.stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
}

.stat {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: flex-start;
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

/* 状态筛选 */
.filters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}

.filter {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  min-height: 44px;
  padding: 0 var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-pill);
  background-color: transparent;
  color: var(--color-text);
  font-size: var(--text-ui);
  cursor: pointer;
  transition:
    border-color var(--transition-fast),
    background-color var(--transition-fast),
    color var(--transition-fast);
}

.filter:hover {
  border-color: var(--color-accent);
}

.filter:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

.filter--active {
  border-color: var(--color-primary);
  background-color: var(--color-primary);
  color: var(--color-nav-text);
}

.filter__count {
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.filter--active .filter__count {
  color: var(--color-apricot);
}

/* 待办列表 */
.list {
  display: grid;
  gap: var(--space-4);
}

.todo {
  border-left-width: 3px;
}

.todo--todo {
  border-left-color: var(--color-status-todo);
}

.todo--doing {
  border-left-color: var(--color-status-doing);
}

.todo--done {
  border-left-color: var(--color-status-done);
}

.todo--paused {
  border-left-color: var(--color-status-paused);
}

.todo--dropped {
  border-left-color: var(--color-status-dropped);
}

.todo__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.todo__title {
  margin: 0;
  font-size: var(--text-card-title);
  line-height: var(--leading-card-title);
  color: var(--color-primary);
}

.todo__due {
  margin: 0 0 var(--space-3);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.todo__goal {
  margin: 0;
  color: var(--color-text);
  line-height: var(--leading-body);
}

.todo__next {
  display: flex;
  align-items: baseline;
  gap: var(--space-3);
  margin-top: var(--space-4);
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
}

.todo__next-label {
  flex-shrink: 0;
  font-size: var(--text-caption);
  letter-spacing: 1px;
  color: var(--color-primary-soft);
}

.todo__next-text {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-primary);
  line-height: var(--leading-ui);
}

/* 阶段进度 */
.progress {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-4);
}

.progress__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-3);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.progress__label {
  color: var(--color-text);
}

.progress__value {
  font-variant-numeric: tabular-nums;
}

.progress__track {
  height: 8px;
  overflow: hidden;
  border-radius: var(--radius-pill);
  background-color: var(--color-border);
}

.progress__fill {
  height: 100%;
  border-radius: inherit;
  background-color: var(--color-accent);
  transition: width var(--transition-base);
}

/* 进展与复盘：展开区域 */
.todo__details {
  display: grid;
  gap: var(--space-4);
  margin-top: var(--space-4);
  padding-top: var(--space-4);
  border-top: 1px solid var(--color-border);
}

/* 状态说明（完成复盘 / 暂停原因 / 放弃原因） */
.note {
  padding: var(--space-3) var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
}

.note__label {
  margin: 0 0 var(--space-1);
  font-size: var(--text-caption);
  letter-spacing: 1px;
  color: var(--color-text-muted);
}

.note__text {
  margin: 0;
  font-size: var(--text-ui);
  line-height: var(--leading-body);
  color: var(--color-text);
}

/* 进展记录时间线 */
.timeline {
  display: grid;
  gap: var(--space-3);
}

.timeline__title {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-primary);
}

.timeline__list {
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  gap: var(--space-3);
}

.timeline__item {
  padding-left: var(--space-4);
  border-left: 2px solid var(--color-border);
}

.timeline__date {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-accent-text);
  font-variant-numeric: tabular-nums;
}

.timeline__summary {
  margin: 2px 0 0;
  font-size: var(--text-ui);
  line-height: var(--leading-body);
  color: var(--color-text);
}

.timeline__meta {
  margin: 4px 0 0;
  font-size: var(--text-caption);
  line-height: var(--leading-caption);
  color: var(--color-text-muted);
}

.timeline__meta-label {
  margin-right: var(--space-2);
  color: var(--color-primary-soft);
}

.timeline__empty {
  margin: 0;
  font-size: var(--text-caption);
  line-height: var(--leading-caption);
  color: var(--color-text-muted);
}

.timeline__failure {
  display: grid;
  justify-items: start;
  gap: var(--space-2);
}

/* 新增进展表单 */
.progress-form {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
}

.progress-form__title {
  margin: 0;
  font-size: var(--text-ui);
  color: var(--color-primary);
}

.progress-form__count {
  margin: calc(-1 * var(--space-1)) 0 0;
  text-align: right;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.progress-form__error {
  margin: 0;
  font-size: var(--text-caption);
  line-height: var(--leading-caption);
  color: var(--color-terracotta-text);
}

.progress-form__actions {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}

/* 复盘入口与状态推进按钮 */
.todo__footer {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}

.action-error {
  margin: 0;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-terracotta);
  border-radius: var(--radius-input);
  background-color: var(--color-surface);
  color: var(--color-terracotta-text);
  font-size: var(--text-caption);
  line-height: 1.6;
}

.action-feedback {
  margin: 0;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-accent);
  border-radius: var(--radius-input);
  background-color: var(--color-surface);
  color: var(--color-accent-text);
  font-size: var(--text-caption);
  line-height: 1.6;
}

.action-feedback--warning {
  border-color: var(--color-terracotta);
  color: var(--color-terracotta-text);
}

.todo__toggle {
  flex: 1;
  min-width: 0;
  width: 100%;
  min-height: 40px;
  padding: 0 var(--space-4);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-input);
  background-color: transparent;
  color: var(--color-text-muted);
  font-size: var(--text-ui);
  cursor: pointer;
  transition:
    border-color var(--transition-fast),
    color var(--transition-fast),
    background-color var(--transition-fast);
}

.todo__toggle:hover {
  border-color: var(--color-accent);
  color: var(--color-primary);
}

.todo__toggle:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

/* 更多状态操作：完成 / 暂停 / 放弃 */
.todo__more {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-4);
  margin-top: var(--space-3);
}

.todo__more-btn {
  min-height: 36px;
  padding: 0;
  border: 0;
  background: none;
  color: var(--color-accent-text);
  font-size: var(--text-ui);
  cursor: pointer;
}

.todo__more-btn:hover:not(:disabled) {
  text-decoration: underline;
  text-underline-offset: 3px;
}

.todo__more-btn:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

.todo__more-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.todo__more-btn--active {
  color: var(--color-primary);
  text-decoration: underline;
  text-underline-offset: 3px;
}

/* 编辑与删除入口：低强调，不与主推进按钮争夺注意力 */
.todo__edit,
.todo__delete {
  min-height: 36px;
  margin-left: 0;
  padding: 0;
  border: 0;
  background: none;
  color: var(--color-text-muted);
  font-size: var(--text-caption);
  cursor: pointer;
}

.todo__delete {
  margin-left: auto;
}

.todo__edit:hover:not(:disabled) {
  color: var(--color-primary);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.todo__delete:hover:not(:disabled) {
  color: var(--color-terracotta-text);
  text-decoration: underline;
  text-underline-offset: 3px;
}

.todo__edit:focus-visible,
.todo__delete:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

.todo__edit:disabled,
.todo__delete:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

/* 行动基本字段编辑区 */
.edit-form {
  display: grid;
  gap: var(--space-3);
  margin-top: var(--space-3);
  padding: var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
}

.edit-form__error {
  margin: 0;
  color: var(--color-terracotta-text);
  font-size: var(--text-caption);
}

.edit-form__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-3);
}

/* 状态说明输入区 */
.note-form {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-3);
  padding: var(--space-4);
  border-radius: var(--radius-input);
  background-color: var(--color-apricot);
}

.note-form__count {
  margin: 0;
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  text-align: right;
}

.note-form__actions {
  display: flex;
  align-items: center;
  gap: var(--space-4);
}

@media (max-width: 860px) {
  .actions__header {
    flex-direction: column;
  }

  .todo__head {
    flex-direction: column;
  }
}

@media (max-width: 640px) {
  .stats {
    grid-template-columns: 1fr;
  }
}
</style>
