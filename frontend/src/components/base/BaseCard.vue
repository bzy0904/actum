<script setup lang="ts">
defineProps<{
  title?: string
}>()
</script>

<template>
  <section class="card">
    <header v-if="title || $slots.header" class="card__header">
      <slot name="header">
        <h3>{{ title }}</h3>
      </slot>
    </header>
    <div class="card__body">
      <slot />
    </div>
    <footer v-if="$slots.footer" class="card__footer">
      <slot name="footer" />
    </footer>
  </section>
</template>

<style scoped>
.card {
  display: flex;
  flex-direction: column;
  background-color: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  box-shadow: var(--shadow-card);
}

.card__header {
  padding: var(--space-6) var(--space-6) 0;
}

.card__body {
  padding: var(--space-6);
}

.card__header + .card__body {
  padding-top: var(--space-4);
}

.card__footer {
  padding: 0 var(--space-6) var(--space-6);
  margin-top: auto;
}
</style>
