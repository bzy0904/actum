<script setup lang="ts">
import { useRouter } from 'vue-router'
import AppLogo from './AppLogo.vue'
import { useAuth } from '../../composables/useAuth'

const router = useRouter()
const { user, isAuthenticated, submitting, logout } = useAuth()

const navItems = [
  { to: '/', label: '首页' },
  { to: '/quick', label: '快速决定' },
  { to: '/impulse', label: '冲动拦截' },
  { to: '/deep', label: '深度思考' },
  { to: '/actions', label: '我的行动' },
  { to: '/growth', label: '我的成长' },
]

async function handleLogout() {
  if (submitting.value) return
  try {
    await logout()
  } catch {
    // 退出失败时保留当前状态，错误提示由后续操作触发
    return
  }
  await router.replace({ name: 'home' })
}
</script>

<template>
  <header class="app-header">
    <div class="app-header__inner">
      <AppLogo />
      <nav class="nav" aria-label="主导航">
        <RouterLink
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="nav__link"
          exact-active-class="nav__link--active"
        >
          {{ item.label }}
        </RouterLink>
      </nav>
      <div class="account">
        <template v-if="isAuthenticated">
          <span class="account__name" :title="user?.username">{{ user?.username }}</span>
          <button type="button" class="account__action" :disabled="submitting" @click="handleLogout">
            退出
          </button>
        </template>
        <RouterLink v-else :to="{ name: 'login' }" class="account__action">登录</RouterLink>
      </div>
    </div>
  </header>
</template>

<style scoped>
.app-header {
  position: sticky;
  top: 0;
  z-index: 10;
  background-color: var(--color-primary);
  color: var(--color-nav-text);
}

.app-header__inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-8);
  width: 100%;
  max-width: var(--layout-max);
  min-height: var(--header-height);
  margin: 0 auto;
  padding: 0 var(--layout-gutter);
}

.nav {
  display: flex;
  align-items: center;
  gap: var(--space-6);
}

.nav__link {
  position: relative;
  padding: var(--space-2) 0;
  font-size: var(--text-ui);
  color: rgba(247, 241, 230, 0.76);
  white-space: nowrap;
}

.nav__link:hover {
  color: var(--color-nav-text);
  text-decoration: none;
}

.nav__link--active {
  color: var(--color-nav-text);
}

.nav__link--active::after {
  content: '';
  position: absolute;
  left: 0;
  right: 0;
  bottom: -2px;
  height: 2px;
  background-color: var(--color-apricot);
}

.account {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  flex-shrink: 0;
}

.account__name {
  max-width: 140px;
  overflow: hidden;
  font-size: var(--text-caption);
  color: var(--color-apricot);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.account__action {
  padding: 0;
  border: none;
  background: none;
  font-size: var(--text-caption);
  color: var(--color-nav-text);
  cursor: pointer;
  white-space: nowrap;
}

.account__action:hover:not(:disabled) {
  color: var(--color-apricot);
  text-decoration: underline;
}

.account__action:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.account__action:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

/* 窄屏：导航换行居中，避免 6 个链接横向撑出视口 */
@media (max-width: 760px) {
  .app-header__inner {
    flex-wrap: wrap;
    justify-content: center;
    gap: var(--space-2);
    padding: var(--space-2) var(--layout-gutter) var(--space-3);
  }

  .nav {
    flex-wrap: wrap;
    justify-content: center;
    gap: var(--space-2) var(--space-4);
  }

  .nav__link {
    padding: var(--space-2) 0;
  }
}
</style>
