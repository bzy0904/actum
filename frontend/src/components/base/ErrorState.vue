<script setup lang="ts">
import BaseButton from './BaseButton.vue'

withDefaults(
  defineProps<{
    title?: string
    description?: string
    retryText?: string
  }>(),
  { title: '加载失败', retryText: '重新加载' },
)

defineEmits<{
  retry: []
}>()
</script>

<template>
  <div class="error" role="alert">
    <h3 class="error__title">{{ title }}</h3>
    <p v-if="description" class="error__description">{{ description }}</p>
    <BaseButton variant="secondary" @click="$emit('retry')">
      {{ retryText }}
    </BaseButton>
  </div>
</template>

<style scoped>
.error {
  display: grid;
  justify-items: start;
  gap: var(--space-3);
  padding: var(--space-6);
  border: 1px solid var(--color-terracotta);
  border-radius: var(--radius-card);
  background-color: var(--color-surface);
}

.error__title {
  font-size: var(--text-card-title);
  color: var(--color-terracotta-text);
}

.error__description {
  color: var(--color-text-muted);
}
</style>
