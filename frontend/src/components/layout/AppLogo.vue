<script setup lang="ts">
import logoMark from '../../assets/brand/logo-mark-inverse.svg'
</script>

<template>
  <RouterLink to="/" class="logo" aria-label="拾念 首页">
    <img class="logo__mark" :src="logoMark" alt="" width="32" height="32" />
    <span class="logo__text">拾念</span>
  </RouterLink>
</template>

<style scoped>
.logo {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--color-nav-text);
}

.logo:hover {
  text-decoration: none;
}

.logo__mark {
  display: block;
  width: 32px;
  height: 32px;
  flex: none;
}

.logo__text {
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  font-weight: 600;
  line-height: 1;
  letter-spacing: 4px;
}
</style>
