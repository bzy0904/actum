<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import BaseButton from './BaseButton.vue'
import BaseInput from './BaseInput.vue'
import BaseTextarea from './BaseTextarea.vue'
import type { GrowthCardFormMode, GrowthCardFormValue } from '../../types/growth'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    /** create：完成行动时沉淀；edit：在我的成长中编辑已有卡片 */
    mode?: GrowthCardFormMode
    /** 来源行动标题，仅用于展示 */
    sourceProject?: string
    /** 编辑模式的初始值；创建模式忽略 */
    initialValue?: GrowthCardFormValue | null
    /** 父级提交中：禁用所有操作，避免重复请求 */
    submitting?: boolean
    /** 父级返回的提交错误，例如成果沉淀保存失败 */
    errorMessage?: string
  }>(),
  {
    mode: 'create',
    sourceProject: '',
    initialValue: null,
    submitting: false,
    errorMessage: '',
  },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  save: [value: GrowthCardFormValue]
  skip: []
}>()

const NAME_MAX = 80
const TEXT_MAX = 1000
const PROOF_MAX = 500

const isEdit = computed(() => props.mode === 'edit')

const dialogRef = ref<HTMLElement | null>(null)
const name = ref('')
const achievement = ref('')
const reflection = ref('')
const proofLink = ref('')
const nameError = ref('')
const achievementError = ref('')
const reflectionError = ref('')
const proofError = ref('')

let lastActive: HTMLElement | null = null

const nameCount = computed(() => name.value.length)
const achievementCount = computed(() => achievement.value.length)
const reflectionCount = computed(() => reflection.value.length)
const proofCount = computed(() => proofLink.value.length)

function resetForm() {
  name.value = ''
  achievement.value = ''
  reflection.value = ''
  proofLink.value = ''
  nameError.value = ''
  achievementError.value = ''
  reflectionError.value = ''
  proofError.value = ''
}

function fillForm(value: GrowthCardFormValue) {
  name.value = value.name
  achievement.value = value.achievement
  reflection.value = value.reflection
  proofLink.value = value.proofLink ?? ''
  nameError.value = ''
  achievementError.value = ''
  reflectionError.value = ''
  proofError.value = ''
}

function close() {
  if (props.submitting) return
  emit('update:modelValue', false)
}

function submit() {
  if (props.submitting) return

  const trimmedName = name.value.trim()
  const trimmedAchievement = achievement.value.trim()
  const trimmedReflection = reflection.value.trim()

  nameError.value = !trimmedName
    ? '请填写能力名称'
    : trimmedName.length > NAME_MAX
      ? `能力名称不能超过 ${NAME_MAX} 字`
      : ''
  achievementError.value = !trimmedAchievement
    ? '请填写具体成果'
    : trimmedAchievement.length > TEXT_MAX
      ? `具体成果不能超过 ${TEXT_MAX} 字`
      : ''
  reflectionError.value = !trimmedReflection
    ? '请填写复盘与收获'
    : trimmedReflection.length > TEXT_MAX
      ? `复盘与收获不能超过 ${TEXT_MAX} 字`
      : ''

  if (nameError.value || achievementError.value || reflectionError.value) return

  const trimmedProof = proofLink.value.trim()
  proofError.value = ''
  if (isEdit.value && trimmedProof) {
    if (trimmedProof.length > PROOF_MAX) {
      proofError.value = `证明链接不能超过 ${PROOF_MAX} 字`
    } else if (!/^https?:\/\/\S+$/i.test(trimmedProof)) {
      proofError.value = '证明链接需以 http:// 或 https:// 开头'
    }
  }
  if (proofError.value) return

  emit('save', {
    name: trimmedName,
    achievement: trimmedAchievement,
    reflection: trimmedReflection,
    ...(isEdit.value ? { proofLink: trimmedProof || null } : {}),
  })
}

function skip() {
  if (props.submitting) return
  emit('skip')
}

function focusableItems(): HTMLElement[] {
  if (!dialogRef.value) return []
  return Array.from(
    dialogRef.value.querySelectorAll<HTMLElement>(
      'button:not(:disabled), input:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
    ),
  )
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    close()
    return
  }
  if (event.key !== 'Tab') return

  // 焦点陷阱：Tab 在弹窗内首尾循环
  const items = focusableItems()
  if (!items.length) return
  const first = items[0]
  const last = items[items.length - 1]
  const active = document.activeElement
  if (event.shiftKey && active === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
  }
}

watch(
  () => props.modelValue,
  async (open) => {
    if (open) {
      lastActive = document.activeElement as HTMLElement | null
      if (isEdit.value && props.initialValue) {
        fillForm(props.initialValue)
      } else {
        resetForm()
      }
      await nextTick()
      dialogRef.value?.querySelector<HTMLInputElement>('input')?.focus()
      return
    }
    lastActive?.focus()
    lastActive = null
  },
)
</script>

<template>
  <Teleport to="body">
    <div v-if="modelValue" class="dialog-overlay" @click.self="close">
      <div
        ref="dialogRef"
        class="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="growth-card-dialog-title"
        @keydown="onKeydown"
      >
        <header class="dialog__header">
          <div>
            <h2 id="growth-card-dialog-title" class="dialog__title">
              {{ isEdit ? '编辑能力卡片' : '沉淀这次成长' }}
            </h2>
            <p v-if="sourceProject" class="dialog__source">来源行动：{{ sourceProject }}</p>
          </div>
          <BaseButton variant="text" :disabled="submitting" @click="close">关闭</BaseButton>
        </header>

        <p class="dialog__intro">
          {{
            isEdit
              ? '修改这张能力卡片的内容。来源行动与完成时间不会改变。'
              : '记下这次行动带来的能力与收获。暂时不想写也可以先跳过，之后在「我的成长」里补充。'
          }}
        </p>

        <div class="dialog__fields">
          <BaseInput
            v-model="name"
            label="能力名称"
            placeholder="例如：沟通协作、项目管理"
            :error="nameError"
            :hint="`${nameCount}/${NAME_MAX}`"
            :disabled="submitting"
          />
          <BaseTextarea
            v-model="achievement"
            label="具体成果"
            placeholder="这次行动实际完成了什么？"
            :rows="3"
            :maxlength="TEXT_MAX"
            :error="achievementError"
            :hint="`${achievementCount}/${TEXT_MAX}`"
            :disabled="submitting"
          />
          <BaseTextarea
            v-model="reflection"
            label="复盘与收获"
            placeholder="学到了什么，还有哪些不足？"
            :rows="3"
            :maxlength="TEXT_MAX"
            :error="reflectionError"
            :hint="`${reflectionCount}/${TEXT_MAX}`"
            :disabled="submitting"
          />
          <BaseInput
            v-if="isEdit"
            v-model="proofLink"
            label="作品 / 证明链接（可选）"
            placeholder="https://…"
            :error="proofError"
            :hint="proofCount ? `${proofCount}/${PROOF_MAX}` : '没有可以留空'"
            :disabled="submitting"
          />
        </div>

        <p v-if="errorMessage" class="dialog__error" role="alert">{{ errorMessage }}</p>

        <div class="dialog__actions">
          <BaseButton
            v-if="isEdit"
            variant="secondary"
            :disabled="submitting"
            @click="close"
          >
            取消
          </BaseButton>
          <BaseButton
            v-else
            variant="secondary"
            :disabled="submitting"
            @click="skip"
          >
            暂时跳过
          </BaseButton>
          <BaseButton :disabled="submitting" @click="submit">
            {{ submitting ? '保存中…' : isEdit ? '保存修改' : '保存并完成' }}
          </BaseButton>
        </div>
      </div>
    </div>
  </Teleport>
</template>

<style scoped>
.dialog-overlay {
  position: fixed;
  inset: 0;
  z-index: 100;
  display: grid;
  place-items: center;
  padding: var(--space-6);
  background-color: rgba(59, 36, 24, 0.42);
}

.dialog {
  width: min(520px, 100%);
  max-height: 90vh;
  overflow-y: auto;
  padding: var(--space-8);
  border-radius: var(--radius-card);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-dialog);
}

.dialog__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-4);
}

.dialog__title {
  font-size: var(--text-card-title);
}

.dialog__source {
  margin-top: var(--space-2);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.dialog__intro {
  margin-top: var(--space-3);
  font-size: var(--text-ui);
  color: var(--color-text-muted);
}

.dialog__fields {
  display: grid;
  gap: var(--space-4);
  margin-top: var(--space-6);
}

.dialog__error {
  margin-top: var(--space-4);
  font-size: var(--text-ui);
  color: var(--color-terracotta-text);
}

.dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-3);
  margin-top: var(--space-8);
}
</style>
