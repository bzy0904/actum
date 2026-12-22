<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  status: 'todo' | 'doing' | 'done' | 'paused' | 'dropped'
}>()

const labels = {
  todo: '待开始',
  doing: '进行中',
  done: '已完成',
  paused: '已暂停',
  dropped: '已放弃',
} as const

const label = computed(() => labels[props.status])
</script>

<template>
  <span class="badge" :class="`badge--${status}`">
    <span class="badge__dot" aria-hidden="true"></span>
    {{ label }}
  </span>
</template>

<style scoped>
.badge {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-1) var(--space-3);
  border-radius: var(--radius-sm);
  background-color: var(--color-apricot);
  font-size: var(--text-caption);
  color: var(--color-primary);
  white-space: nowrap;
}

.badge__dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background-color: var(--color-status-todo);
}

.badge--doing .badge__dot {
  background-color: var(--color-status-doing);
}

.badge--done .badge__dot {
  background-color: var(--color-status-done);
}

.badge--paused .badge__dot {
  background-color: var(--color-status-paused);
}

.badge--dropped .badge__dot {
  background-color: var(--color-status-dropped);
}
</style>
