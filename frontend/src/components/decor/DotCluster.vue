<script setup lang="ts">
/**
 * 波点装饰：页面边角的圆点组，默认与首页原有波点一致。
 *
 * 仅作氛围装饰：绝对定位于最近的定位父级右上角，不参与交互，
 * 尺寸与透明度可通过 props 调整；响应式隐藏交给使用方控制。
 */
withDefaults(
  defineProps<{
    /** 宽度，如 '160px' */
    width?: string
    /** 高度，如 '120px' */
    height?: string
    /** 圆点直径，如 '2px' */
    dotSize?: string
    /** 点阵间距，如 '20px' */
    gap?: string
    /** 整体透明度，视觉规范建议 0.15–0.25 */
    opacity?: number
    /** 圆点颜色，默认焦糖棕 */
    color?: string
  }>(),
  {
    width: '160px',
    height: '120px',
    dotSize: '2px',
    gap: '20px',
    opacity: 0.18,
    color: 'var(--color-accent)',
  },
)
</script>

<template>
  <span
    class="dot-cluster"
    aria-hidden="true"
    :style="{
      width,
      height,
      opacity,
      backgroundImage: `radial-gradient(${color} ${dotSize}, transparent ${dotSize})`,
      backgroundSize: `${gap} ${gap}`,
    }"
  ></span>
</template>

<style scoped>
.dot-cluster {
  position: absolute;
  top: 0;
  right: 0;
  pointer-events: none;
}
</style>
