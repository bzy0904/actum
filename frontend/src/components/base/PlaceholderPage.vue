<script setup lang="ts">
defineProps<{
  title: string
  description?: string
}>()
</script>

<template>
  <section class="page">
    <h1>{{ title }}</h1>
    <p v-if="description" class="page__description">{{ description }}</p>
    <slot />
  </section>
</template>

<style scoped>
.page {
  display: grid;
  gap: var(--space-4);
  justify-items: start;
}

.page__description {
  max-width: var(--layout-prose);
  color: var(--color-text-muted);
}
</style>
