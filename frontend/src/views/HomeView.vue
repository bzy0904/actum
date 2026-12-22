<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import BaseCard from '../components/base/BaseCard.vue'
import BaseTextarea from '../components/base/BaseTextarea.vue'
import DotCluster from '../components/decor/DotCluster.vue'

type BackendStatus = 'checking' | 'ok' | 'error'

const router = useRouter()
const question = ref('')
const backendStatus = ref<BackendStatus>('checking')

const trimmedQuestion = computed(() => question.value.trim())
const canStart = computed(() => trimmedQuestion.value.length > 0)

const statusText = computed(() => {
  if (backendStatus.value === 'ok') return '正常'
  if (backendStatus.value === 'error') return '不可用'
  return '检测中'
})

const modes = [
  {
    route: 'quick',
    title: '快速决定',
    description: '日常小事不必纠结太久，帮你在几分钟内看清方向。',
  },
  {
    route: 'impulse',
    title: '冲动拦截',
    description: '想立刻下单或做决定时，先停一下，看看真正的动机和代价。',
  },
  {
    route: 'deep',
    title: '深度思考',
    description: '重要的人生选择，陪你一轮一轮梳理，直到想清楚。',
  },
]

function startMode(route: string) {
  if (!canStart.value) return
  router.push({ name: route, query: { q: trimmedQuestion.value } })
}

onMounted(async () => {
  try {
    const res = await fetch('/api/v1/health')
    const body = await res.json()
    backendStatus.value = res.ok && body.success ? 'ok' : 'error'
  } catch {
    backendStatus.value = 'error'
  }
})
</script>

<template>
  <div class="home">
    <section class="hero">
      <DotCluster class="hero__dots" />
      <h1 class="hero__title">
        <span class="hero__line">人生如水，奔流不息</span>
        <span class="hero__line">人生如棋，落子无悔</span>
      </h1>
      <p class="hero__subtitle">犹豫不决，请先尝试</p>
    </section>

    <BaseCard class="ask">
      <BaseTextarea
        v-model="question"
        label="你现在在犹豫什么？"
        placeholder="例如：要不要跨专业考研？要不要去实习？要不要参加这个比赛？"
        :rows="4"
        :maxlength="300"
        hint="学习、实习、就业、关系与生活，任何正在犹豫的事都可以说出来。"
      />
      <p v-if="!canStart" class="ask__hint">写下你的问题后，再选择一种方式。</p>

      <div class="modes">
        <button
          v-for="mode in modes"
          :key="mode.route"
          type="button"
          class="mode"
          :disabled="!canStart"
          :aria-disabled="!canStart"
          @click="startMode(mode.route)"
        >
          <span class="mode__title">{{ mode.title }}</span>
          <span class="mode__desc">{{ mode.description }}</span>
          <span class="mode__action" aria-hidden="true">开始 →</span>
        </button>
      </div>
    </BaseCard>

    <p class="home__status">服务状态：{{ statusText }}</p>
  </div>
</template>

<style scoped>
.home {
  display: grid;
  gap: var(--space-12);
}

.hero {
  position: relative;
  display: grid;
  justify-items: center;
  gap: var(--space-4);
  padding: var(--space-8) var(--space-4) var(--space-4);
  text-align: center;
}

/* 波点样式由 DotCluster 组件提供，这里只控制窄屏隐藏 */
.hero__dots {
  pointer-events: none;
}

.hero__title {
  display: grid;
  gap: var(--space-3);
  font-size: clamp(36px, 4.5vw, 52px);
  font-weight: 700;
  line-height: var(--leading-heading);
  letter-spacing: 4px;
}

.hero__line {
  display: block;
}

.hero__subtitle {
  margin-top: var(--space-2);
  font-size: var(--text-card-title);
  font-weight: 700;
  letter-spacing: 2px;
  color: var(--color-accent);
}

.ask {
  max-width: 960px;
  width: 100%;
  margin: 0 auto;
}

.ask__hint {
  margin-top: var(--space-3);
  font-size: var(--text-caption);
  color: var(--color-text-muted);
}

.modes {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: var(--space-4);
  margin-top: var(--space-6);
}

.mode {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-6);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card);
  background-color: var(--color-bg);
  text-align: left;
  cursor: pointer;
  transition:
    border-color var(--transition-fast),
    box-shadow var(--transition-fast),
    transform var(--transition-base);
}

.mode:hover:not(:disabled) {
  border-color: var(--color-accent);
  box-shadow: var(--shadow-card);
}

.mode:focus-visible {
  outline: var(--focus-ring);
  outline-offset: var(--focus-offset);
}

.mode:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.mode__title {
  font-family: var(--font-serif-cn);
  font-size: var(--text-card-title);
  font-weight: 600;
  color: var(--color-primary);
}

.mode__desc {
  font-size: var(--text-ui);
  color: var(--color-text-muted);
}

.mode__action {
  margin-top: var(--space-2);
  font-size: var(--text-caption);
  color: var(--color-accent-text);
}

.home__status {
  font-size: var(--text-caption);
  color: var(--color-text-muted);
  text-align: center;
}

@media (max-width: 900px) {
  .modes {
    grid-template-columns: 1fr;
  }

  .hero__dots {
    display: none;
  }
}
</style>
