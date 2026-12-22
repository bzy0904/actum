<script setup lang="ts">
withDefaults(
  defineProps<{
    title?: string
    description?: string
  }>(),
  { title: '暂无内容' },
)
</script>

<template>
  <div class="empty">
    <h3 class="empty__title">{{ title }}</h3>
    <p v-if="description" class="empty__description">{{ description }}</p>
    <div v-if="$slots.default" class="empty__action">
      <slot />
    </div>
  </div>
</template>

<style scoped>
.empty {
  display: grid;
  justify-items: center;
  gap: var(--space-3);
  padding: var(--space-12) var(--space-6);
  text-align: center;
}

.empty__title {
  font-size: var(--text-card-title);
}

.empty__description {
  max-width: 480px;
  color: var(--color-text-muted);
}

.empty__action {
  margin-top: var(--space-2);
}
</style>
