<script setup lang="ts">
/**
 * 叶片装饰：线性手绘风格的单枝叶片，默认 48×48。
 *
 * 颜色继承 currentColor，默认叶绿；尺寸可由使用方 class 覆盖。
 * 纯装饰：不参与交互，对读屏隐藏。
 */
</script>

<template>
  <svg
    class="leaf-sprig"
    viewBox="0 0 48 48"
    fill="none"
    aria-hidden="true"
    focusable="false"
  >
    <path
      d="M24 45V27"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
    />
    <path
      d="M24 31c0-8-6-14-14-16 2 9 7 14 14 16Z"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
    <path
      d="M24 25c0-7 6-12 14-13-2 8-7 12-14 13Z"
      stroke="currentColor"
      stroke-width="1.8"
      stroke-linecap="round"
      stroke-linejoin="round"
    />
  </svg>
</template>

<style scoped>
.leaf-sprig {
  width: 48px;
  height: 48px;
  color: var(--color-leaf);
  pointer-events: none;
}
</style>
