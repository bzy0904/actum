<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import BaseInput from '../components/base/BaseInput.vue'
import { useAuth } from '../composables/useAuth'

const router = useRouter()
const route = useRoute()
const { login, submitting, error } = useAuth()

const identifier = ref('')
const password = ref('')

const canSubmit = computed(
  () => identifier.value.trim().length > 0 && password.value.length > 0,
)

/** 只接受站内路径，避免被外部地址当作跳板 */
function redirectTarget(): string {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') ? target : '/'
}

async function submit() {
  if (!canSubmit.value || submitting.value) return
  try {
    await login(identifier.value.trim(), password.value)
    await router.replace(redirectTarget())
  } catch {
    // 错误提示已由 useAuth 统一写入 error
  }
}
</script>

<template>
  <div class="auth">
    <BaseCard class="auth__card" title="登录拾念">
      <form class="auth__form" @submit.prevent="submit">
        <BaseInput
          v-model="identifier"
          label="用户名或邮箱"
          placeholder="请输入用户名或邮箱"
          hint="用户名和邮箱都可以用来登录。"
        />
        <BaseInput
          v-model="password"
          label="密码"
          type="password"
          placeholder="请输入密码"
        />
        <p v-if="error" class="auth__error" role="alert">{{ error }}</p>
        <BaseButton type="submit" :disabled="!canSubmit || submitting">
          {{ submitting ? '登录中…' : '登录' }}
        </BaseButton>
      </form>
      <p class="auth__switch">
        还没有账号？
        <RouterLink :to="{ name: 'register', query: route.query }">注册新账号</RouterLink>
      </p>
    </BaseCard>
  </div>
</template>

<style scoped>
.auth {
  display: grid;
  justify-items: center;
  padding: var(--space-8) 0;
}

.auth__card {
  width: 100%;
  max-width: 440px;
}

.auth__form {
  display: grid;
  gap: var(--space-4);
}

.auth__error {
  font-size: var(--text-caption);
  color: var(--color-terracotta-text);
}

.auth__switch {
  margin-top: var(--space-4);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.auth__switch a {
  color: var(--color-accent-text);
}
</style>
