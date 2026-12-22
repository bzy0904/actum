<script setup lang="ts">
import { useId } from 'vue'

withDefaults(
  defineProps<{
    modelValue: string
    label?: string
    placeholder?: string
    hint?: string
    error?: string
    rows?: number
    maxlength?: number
    disabled?: boolean
  }>(),
  { rows: 4, disabled: false },
)

defineEmits<{
  'update:modelValue': [value: string]
}>()

const textareaId = useId()
</script>

<template>
  <div class="field">
    <label v-if="label" :for="textareaId" class="field__label">{{ label }}</label>
    <textarea
      :id="textareaId"
      :value="modelValue"
      :placeholder="placeholder"
      :rows="rows"
      :maxlength="maxlength"
      :disabled="disabled"
      :aria-invalid="Boolean(error)"
      :aria-describedby="hint || error ? `${textareaId}-msg` : undefined"
      class="field__control"
      :class="{ 'field__control--error': error }"
      @input="$emit('update:modelValue', ($event.target as HTMLTextAreaElement).value)"
    />
    <p v-if="error || hint" :id="`${textareaId}-msg`" class="field__msg" :class="{ 'field__msg--error': error }">
      {{ error || hint }}
    </p>
  </div>
</template>

<style scoped>
.field {
  display: grid;
  gap: var(--space-2);
}

.field__label {
  font-size: var(--text-ui);
  color: var(--color-text);
}

.field__control {
  width: 100%;
  min-height: 120px;
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--color-border-strong);
  border-radius: var(--radius-input);
  background-color: var(--color-surface);
  color: var(--color-text);
  font-size: var(--text-body);
  line-height: var(--leading-body);
  resize: vertical;
  transition:
    border-color var(--transition-fast),
    box-shadow var(--transition-fast);
}

.field__control::placeholder {
  color: var(--color-text-muted);
}

.field__control:hover:not(:disabled) {
  border-color: var(--color-accent);
}

.field__control:focus {
  outline: none;
  border-color: var(--color-accent);
  box-shadow: 0 0 0 3px rgba(181, 121, 63, 0.18);
}

.field__control:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.field__control--error {
  border-color: var(--color-terracotta);
}

.field__msg {
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.field__msg--error {
  color: var(--color-terracotta-text);
}
</style>
