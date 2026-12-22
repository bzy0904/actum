<script setup lang="ts">
/**
 * 手绘线条：用于标题下划线的轻微起伏短线，默认宽 120、线宽 2。
 *
 * 颜色继承 currentColor，默认焦糖棕；尺寸可由使用方 class 覆盖。
 * 纯装饰：不参与交互，对读屏隐藏。
 */
</script>

<template>
  <svg
    class="hand-line"
    viewBox="0 0 120 12"
    fill="none"
    preserveAspectRatio="none"
    aria-hidden="true"
    focusable="false"
  >
    <path
      d="M2 8c18-6 34 2 52-2 16-3 32 4 48 0"
      stroke="currentColor"
      stroke-width="2"
      stroke-linecap="round"
    />
  </svg>
</template>

<style scoped>
.hand-line {
  display: block;
  width: 120px;
  height: 12px;
  color: var(--color-accent);
  pointer-events: none;
}
</style>
