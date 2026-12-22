<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import BaseButton from '../components/base/BaseButton.vue'
import BaseCard from '../components/base/BaseCard.vue'
import BaseInput from '../components/base/BaseInput.vue'
import { useAuth } from '../composables/useAuth'

const router = useRouter()
const route = useRoute()
const { register, submitting, error } = useAuth()

const username = ref('')
const email = ref('')
const password = ref('')

const passwordHint = computed(() => {
  if (password.value.length === 0) return '密码需要 8–64 位。'
  if (password.value.length < 8) return '密码至少 8 位。'
  return '密码需要 8–64 位。'
})

const canSubmit = computed(
  () =>
    username.value.trim().length >= 3 &&
    password.value.length >= 8 &&
    password.value.length <= 64,
)

function redirectTarget(): string {
  const target = route.query.redirect
  return typeof target === 'string' && target.startsWith('/') ? target : '/'
}

async function submit() {
  if (!canSubmit.value || submitting.value) return
  try {
    await register({
      username: username.value.trim(),
      email: email.value.trim(),
      password: password.value,
    })
    await router.replace(redirectTarget())
  } catch {
    // 错误提示已由 useAuth 统一写入 error
  }
}
</script>

<template>
  <div class="auth">
    <BaseCard class="auth__card" title="注册拾念">
      <form class="auth__form" @submit.prevent="submit">
        <BaseInput
          v-model="username"
          label="用户名"
          placeholder="3–40 个字符，支持中英文"
          hint="用户名必填，登录时也可以使用邮箱。"
        />
        <BaseInput
          v-model="email"
          label="邮箱（选填）"
          placeholder="用于以后找回账号，可跳过"
        />
        <BaseInput
          v-model="password"
          label="密码"
          type="password"
          placeholder="请输入密码"
          :hint="passwordHint"
        />
        <p class="auth__notice">
          注册后，你在当前浏览器未登录时记录的行动、成长卡片与决定都会保留，并归入这个账号。
        </p>
        <p v-if="error" class="auth__error" role="alert">{{ error }}</p>
        <BaseButton type="submit" :disabled="!canSubmit || submitting">
          {{ submitting ? '注册中…' : '注册并登录' }}
        </BaseButton>
      </form>
      <p class="auth__switch">
        已经有账号？
        <RouterLink :to="{ name: 'login', query: route.query }">去登录</RouterLink>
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

.auth__notice {
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  line-height: var(--leading-body, 1.6);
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
