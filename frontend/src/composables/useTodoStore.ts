import { ref, watch } from 'vue'
import { ApiError, toErrorMessage } from '../api/http'
import { useAuth } from './useAuth'
import {
  createTodoProgress,
  fetchTodoProgress,
  type CreateProgressInput,
} from '../api/progress'
import {
  createTodo as createTodoApi,
  deleteTodo as deleteTodoApi,
  fetchTodos,
  patchTodoStatus,
  updateTodo as updateTodoApi,
  type CreateTodoInput,
  type UpdateTodoInput,
} from '../api/todos'
import type { TodoItem, TodoProgressEntry, TodoStatus } from '../types/todo'

/**
 * 「我的行动」store（模块级单例）。
 *
 * 数据按当前账号隔离：身份变化时清空内存缓存，刷新页面后从后端恢复；
 * 不做本地持久化（身份只由后端 Cookie 决定）。
 */
const todos = ref<TodoItem[]>([])
const loading = ref(false)
const error = ref<string | null>(null)

/** 进展按行动隔离：展开某张卡片时才加载，避免列表页批量请求 */
const progressByTodo = ref<Record<string, TodoProgressEntry[]>>({})
const progressStateByTodo = ref<
  Record<string, { loading: boolean; loaded: boolean; error: string | null }>
>({})
const inflightProgress: Record<string, Promise<void> | null> = {}

let inflightLoad: Promise<void> | null = null

const auth = useAuth()
/** 每次身份变化都递增；旧请求即使更晚返回，也不能写入新身份的缓存 */
let cacheGeneration = 0

function clearAccountCache(): void {
  cacheGeneration += 1
  todos.value = []
  loading.value = false
  error.value = null
  progressByTodo.value = {}
  progressStateByTodo.value = {}
  inflightLoad = null
  for (const todoId of Object.keys(inflightProgress)) {
    delete inflightProgress[todoId]
  }
}

// 登录、退出、账号切换以及 App 处理 401 时调用 auth.clear() 都会经过这里。
watch(() => auth.user.value?.id ?? null, clearAccountCache, { flush: 'sync' })

export function useTodoStore() {
  /** 从后端读取当前账号的全部待办；同一身份内并发调用复用同一次请求 */
  async function loadTodos(): Promise<void> {
    if (inflightLoad) return inflightLoad
    const generation = cacheGeneration
    loading.value = true
    error.value = null
    const task = (async () => {
      try {
        const items = await fetchTodos()
        if (generation !== cacheGeneration) return
        todos.value = items
      } catch (err) {
        if (generation !== cacheGeneration) return
        error.value = toErrorMessage(err)
      } finally {
        // 同一身份只会有一个在途列表请求；旧代次不能影响新请求
        if (generation === cacheGeneration) {
          loading.value = false
          inflightLoad = null
        }
      }
    })()
    inflightLoad = task
    return task
  }

  /** 创建待办：同一确认动作沿用同一个幂等键，重试不会重复创建 */
  async function createTodo(input: CreateTodoInput, idempotencyKey: string): Promise<TodoItem> {
    const generation = cacheGeneration
    const item = await createTodoApi(input, idempotencyKey)
    if (generation === cacheGeneration) {
      todos.value = [item, ...todos.value]
    }
    return item
  }

  /** 编辑基本字段，并以后端返回的最新 version 替换当前账号列表项 */
  async function updateTodo(id: string, input: UpdateTodoInput, version?: number): Promise<TodoItem> {
    const current = todos.value.find((todo) => todo.id === id)
    if (!current) {
      throw new ApiError(404, 'TODO_NOT_FOUND', '这条行动不存在，可能已被删除。')
    }
    const generation = cacheGeneration
    const updated = await updateTodoApi(id, input, version ?? current.version ?? 0)
    if (generation === cacheGeneration) {
      todos.value = todos.value.map((todo) => (todo.id === id ? updated : todo))
    }
    return updated
  }

  /**
   * 修改状态：使用当前版本号做乐观锁。
   * 版本冲突时抛出 ApiError，由调用方提示并刷新列表。
   * 返回更新后的行动；行动不在列表中时返回 null。
   */
  async function changeStatus(
    id: string,
    status: TodoStatus,
    statusNote?: string,
  ): Promise<TodoItem | null> {
    const current = todos.value.find((todo) => todo.id === id)
    if (!current) return null
    if (current.status === status) return current
    const generation = cacheGeneration
    const updated = await patchTodoStatus(id, status, current.version ?? 0, statusNote)
    if (generation === cacheGeneration) {
      todos.value = todos.value.map((todo) => (todo.id === id ? updated : todo))
    }
    return updated
  }

  /** 删除行动：接口成功后才从列表移除；失败时抛出错误，原列表保持不变 */
  async function deleteTodo(id: string): Promise<void> {
    const generation = cacheGeneration
    await deleteTodoApi(id)
    if (generation !== cacheGeneration) return
    todos.value = todos.value.filter((todo) => todo.id !== id)

    const nextProgress = { ...progressByTodo.value }
    delete nextProgress[id]
    progressByTodo.value = nextProgress

    const nextProgressState = { ...progressStateByTodo.value }
    delete nextProgressState[id]
    progressStateByTodo.value = nextProgressState
  }

  /** 读取某个行动的进展；同一身份、同一行动并发调用复用同一次请求 */
  async function loadProgress(todoId: string): Promise<void> {
    const running = inflightProgress[todoId]
    if (running) return running

    const generation = cacheGeneration
    progressStateByTodo.value = {
      ...progressStateByTodo.value,
      [todoId]: { loading: true, loaded: false, error: null },
    }
    const task = (async () => {
      try {
        const items = await fetchTodoProgress(todoId)
        if (generation !== cacheGeneration) return
        progressByTodo.value = { ...progressByTodo.value, [todoId]: items }
        progressStateByTodo.value = {
          ...progressStateByTodo.value,
          [todoId]: { loading: false, loaded: true, error: null },
        }
      } catch (err) {
        if (generation !== cacheGeneration) return
        progressStateByTodo.value = {
          ...progressStateByTodo.value,
          [todoId]: { loading: false, loaded: false, error: toErrorMessage(err) },
        }
      } finally {
        if (generation === cacheGeneration) {
          inflightProgress[todoId] = null
        }
      }
    })()
    inflightProgress[todoId] = task
    return task
  }

  /** 新增进展：成功后直接插到时间线顶部，不整页重拉 */
  async function addProgress(
    todoId: string,
    input: CreateProgressInput,
    idempotencyKey: string,
  ): Promise<TodoProgressEntry> {
    const generation = cacheGeneration
    const entry = await createTodoProgress(todoId, input, idempotencyKey)
    if (generation !== cacheGeneration) return entry
    progressByTodo.value = {
      ...progressByTodo.value,
      [todoId]: [entry, ...(progressByTodo.value[todoId] ?? [])],
    }
    progressStateByTodo.value = {
      ...progressStateByTodo.value,
      [todoId]: { loading: false, loaded: true, error: null },
    }
    return entry
  }

  return {
    todos,
    loading,
    error,
    loadTodos,
    createTodo,
    updateTodo,
    deleteTodo,
    changeStatus,
    progressByTodo,
    progressStateByTodo,
    loadProgress,
    addProgress,
  }
}

/** 版本冲突判定，供页面区分「需要刷新」与其他错误 */
export function isVersionConflict(err: unknown): boolean {
  return err instanceof ApiError && err.code === 'VERSION_CONFLICT'
}
