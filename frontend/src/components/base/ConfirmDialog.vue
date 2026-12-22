<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import BaseButton from './BaseButton.vue'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    message?: string
    confirmText?: string
    cancelText?: string
  }>(),
  { confirmText: '确认', cancelText: '取消' },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  confirm: []
  cancel: []
}>()

const confirmButton = ref<InstanceType<typeof BaseButton> | null>(null)
const dialogRef = ref<HTMLElement | null>(null)
let lastActive: HTMLElement | null = null

function close() {
  emit('update:modelValue', false)
  emit('cancel')
}

function confirm() {
  emit('update:modelValue', false)
  emit('confirm')
}

function focusableItems(): HTMLElement[] {
  if (!dialogRef.value) return []
  return Array.from(
    dialogRef.value.querySelectorAll<HTMLElement>(
      'button:not(:disabled), [href], input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
    ),
  )
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    close()
    return
  }
  if (event.key !== 'Tab') return

  // 焦点陷阱：Tab 在弹窗内首尾循环，不跑到遮罩后的页面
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
      await nextTick()
      ;(confirmButton.value?.$el as HTMLElement | undefined)?.focus()
      return
    }
    // 关闭后把焦点还给触发按钮
    lastActive?.focus()
    lastActive = null
  },
)
</script>

<template>
  <Teleport to="body">
    <div
      v-if="modelValue"
      class="dialog-overlay"
      @click.self="close"
    >
      <div
        ref="dialogRef"
        class="dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        @keydown="onKeydown"
      >
        <h2 id="confirm-dialog-title" class="dialog__title">{{ title }}</h2>
        <p v-if="message" class="dialog__message">{{ message }}</p>
        <div class="dialog__actions">
          <BaseButton variant="secondary" @click="close">{{ cancelText }}</BaseButton>
          <BaseButton ref="confirmButton" @click="confirm">{{ confirmText }}</BaseButton>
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
  width: min(440px, 100%);
  padding: var(--space-8);
  border-radius: var(--radius-card);
  background-color: var(--color-surface);
  box-shadow: var(--shadow-dialog);
}

.dialog__title {
  font-size: var(--text-card-title);
  margin-bottom: var(--space-3);
}

.dialog__message {
  color: var(--color-text-muted);
}

.dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: var(--space-3);
  margin-top: var(--space-8);
}
</style>
