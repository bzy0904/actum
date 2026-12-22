<script setup lang="ts">
import { onMounted, onUnmounted } from 'vue'
import { useRouter } from 'vue-router'
import AppFooter from './components/layout/AppFooter.vue'
import AppHeader from './components/layout/AppHeader.vue'
import { AUTH_REQUIRED_EVENT } from './api/http'
import { useAuth } from './composables/useAuth'

const router = useRouter()
const { clear } = useAuth()

/** 后端判定未登录：清空账号状态并带上原路径去登录页 */
function handleAuthRequired() {
  clear()
  const current = router.currentRoute.value
  if (current.name === 'login' || current.name === 'register') return
  void router.replace({ name: 'login', query: { redirect: current.fullPath } })
}

onMounted(() => {
  window.addEventListener(AUTH_REQUIRED_EVENT, handleAuthRequired)
})

onUnmounted(() => {
  window.removeEventListener(AUTH_REQUIRED_EVENT, handleAuthRequired)
})
</script>

<template>
  <div class="app-shell">
    <AppHeader />
    <main class="app-main">
      <RouterView />
    </main>
    <AppFooter />
  </div>
</template>

<style scoped>
.app-shell {
  display: flex;
  flex-direction: column;
  min-height: 100vh;
}

.app-main {
  flex: 1;
  width: 100%;
  max-width: var(--layout-max);
  margin: 0 auto;
  padding: var(--space-12) var(--layout-gutter) var(--space-16);
}
</style>
