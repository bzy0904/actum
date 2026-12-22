<script setup lang="ts">
/**
 * 「瓶中答案」玻璃瓶插画（C2.1 静态 / C2.2 抽取动画）。
 *
 * 纯 SVG：软木塞 + 玻璃瓶身 + 6 张卷起的纸条 + 1 张抽取时升起的纸条。
 * - 不含答案文字；
 * - 6 张静态纸条被瓶身裁剪，按后→前分层、角度各异，瓶口下方预留抽取空间；
 * - C2.2 只做位移与淡入淡出：软木塞轻抬、一张纸条沿预留空间上浮，由 `drawing` 驱动；
 * - 使用奶油白、暖米、燕麦色，避免高饱和与光效。
 */
withDefaults(defineProps<{ drawing?: boolean }>(), { drawing: false })
</script>

<template>
  <svg
    class="bottle-svg"
    :class="{ 'is-drawing': drawing }"
    viewBox="0 0 240 340"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    focusable="false"
  >
    <defs>
      <path
        id="bottleShape"
        d="M92 54 L92 92 C92 106 78 112 66 122 C46 138 36 156 36 178 L36 284 C36 300 52 312 72 312 L168 312 C188 312 204 300 204 284 L204 178 C204 156 194 138 174 122 C162 112 148 106 148 92 L148 54 Z"
      />
      <clipPath id="bottleInner">
        <use href="#bottleShape" />
      </clipPath>
      <linearGradient id="bottleBody" x1="40" y1="130" x2="200" y2="300" gradientUnits="userSpaceOnUse">
        <stop offset="0" stop-color="#FFFDF8" stop-opacity="0.96" />
        <stop offset="0.45" stop-color="#FBF4E7" stop-opacity="0.84" />
        <stop offset="1" stop-color="#F1E3CD" stop-opacity="0.72" />
      </linearGradient>
      <linearGradient id="bottleSheen" x1="36" y1="150" x2="204" y2="150" gradientUnits="userSpaceOnUse">
        <stop offset="0" stop-color="#FFFFFF" stop-opacity="0.6" />
        <stop offset="0.32" stop-color="#FFFFFF" stop-opacity="0.1" />
        <stop offset="0.72" stop-color="#FFFFFF" stop-opacity="0.02" />
        <stop offset="1" stop-color="#FFFFFF" stop-opacity="0.22" />
      </linearGradient>
      <linearGradient id="paperLight" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="#E7D1B0" />
        <stop offset="0.35" stop-color="#FBF2E3" />
        <stop offset="1" stop-color="#F1E1C8" />
      </linearGradient>
      <linearGradient id="paperWarm" x1="0" y1="0" x2="1" y2="0">
        <stop offset="0" stop-color="#DFC6A2" />
        <stop offset="0.42" stop-color="#F5E8D2" />
        <stop offset="1" stop-color="#EBD7BC" />
      </linearGradient>
    </defs>

    <!-- 落地柔影 -->
    <ellipse cx="120" cy="323" rx="76" ry="9" fill="#C6A57B" opacity="0.16" />

    <!-- 瓶身玻璃底色 -->
    <use href="#bottleShape" fill="url(#bottleBody)" />

    <!-- 瓶内纸条（被瓶身裁剪） -->
    <g clip-path="url(#bottleInner)">
      <!-- 瓶底内侧暖影 -->
      <ellipse cx="120" cy="302" rx="72" ry="14" fill="#C9A87C" opacity="0.1" />

      <!-- 后排左：竖式卷轴 -->
      <g transform="translate(56 150) rotate(-22)" opacity="0.95">
        <rect width="32" height="108" rx="16" fill="url(#paperWarm)" stroke="#C9AA80" stroke-width="1.4" />
        <ellipse cx="16" cy="6" rx="16" ry="8" fill="#FBF2E3" stroke="#C9AA80" stroke-width="1.3" />
        <path d="M6 6 C8 -1 22 -2 27 4" stroke="#D2B791" stroke-width="1.2" fill="none" />
        <ellipse cx="16" cy="102" rx="16" ry="9" fill="#F2E2CA" stroke="#C9AA80" stroke-width="1.3" />
        <path d="M7 102 C10 110 22 110 25 103" stroke="#D2B791" stroke-width="1.2" fill="none" />
        <rect x="9" y="12" width="4" height="84" rx="2" fill="#DFC9A8" opacity="0.75" />
      </g>

      <!-- 后排右：竖式卷轴，反向倾斜 -->
      <g transform="translate(152 146) rotate(20)" opacity="0.95">
        <rect width="32" height="112" rx="16" fill="url(#paperLight)" stroke="#C9AA80" stroke-width="1.4" />
        <ellipse cx="16" cy="6" rx="16" ry="8" fill="#FDF7EC" stroke="#C9AA80" stroke-width="1.3" />
        <path d="M6 6 C8 -1 22 -2 27 4" stroke="#D2B791" stroke-width="1.2" fill="none" />
        <ellipse cx="16" cy="106" rx="16" ry="9" fill="#F5E8D4" stroke="#C9AA80" stroke-width="1.3" />
        <path d="M7 106 C10 114 22 114 25 107" stroke="#D2B791" stroke-width="1.2" fill="none" />
        <rect x="9" y="12" width="4" height="88" rx="2" fill="#E2CDAC" opacity="0.75" />
      </g>

      <!-- 中左：竖式卷轴，轻微倾斜 -->
      <g transform="translate(70 182) rotate(-9)">
        <rect width="36" height="116" rx="18" fill="url(#paperLight)" stroke="#C4A276" stroke-width="1.5" />
        <ellipse cx="18" cy="7" rx="18" ry="9" fill="#FDF6EA" stroke="#C4A276" stroke-width="1.4" />
        <path d="M7 7 C9 -1 25 -2 31 5" stroke="#CFB38C" stroke-width="1.3" fill="none" />
        <ellipse cx="18" cy="109" rx="18" ry="10" fill="#F3E4CD" stroke="#C4A276" stroke-width="1.4" />
        <path d="M8 109 C11 118 25 118 28 110" stroke="#CFB38C" stroke-width="1.3" fill="none" />
        <rect x="10" y="14" width="4.5" height="90" rx="2.2" fill="#DEC7A5" opacity="0.8" />
        <rect x="24" y="16" width="2.5" height="86" rx="1.2" fill="#E8D5B7" opacity="0.6" />
      </g>

      <!-- 中右：竖式卷轴 -->
      <g transform="translate(132 190) rotate(12)">
        <rect width="34" height="112" rx="17" fill="url(#paperWarm)" stroke="#C6A57B" stroke-width="1.5" />
        <ellipse cx="17" cy="7" rx="17" ry="9" fill="#FCF4E6" stroke="#C6A57B" stroke-width="1.4" />
        <path d="M7 7 C9 -1 24 -2 29 5" stroke="#D0B48D" stroke-width="1.3" fill="none" />
        <ellipse cx="17" cy="105" rx="17" ry="10" fill="#F2E3CC" stroke="#C6A57B" stroke-width="1.4" />
        <path d="M8 105 C11 114 24 114 27 106" stroke="#D0B48D" stroke-width="1.3" fill="none" />
        <rect x="9" y="14" width="4.5" height="86" rx="2.2" fill="#DDC6A4" opacity="0.8" />
      </g>

      <!-- 前中：略高的竖卷，压在前排之上 -->
      <g transform="translate(98 200) rotate(-4)">
        <rect width="36" height="104" rx="18" fill="url(#paperLight)" stroke="#C2A074" stroke-width="1.5" />
        <ellipse cx="18" cy="7" rx="18" ry="9" fill="#FFFAF1" stroke="#C2A074" stroke-width="1.4" />
        <path d="M7 7 C9 0 25 -1 31 6" stroke="#CDB18A" stroke-width="1.3" fill="none" />
        <ellipse cx="18" cy="97" rx="18" ry="10" fill="#F7ECDA" stroke="#C2A074" stroke-width="1.4" />
        <path d="M8 97 C11 106 25 106 28 98" stroke="#CDB18A" stroke-width="1.3" fill="none" />
        <rect x="10" y="14" width="4.5" height="78" rx="2.2" fill="#E0CAA8" opacity="0.75" />
      </g>

      <!-- 前排：横放的小纸卷 -->
      <g transform="translate(74 268) rotate(8)">
        <rect width="92" height="26" rx="13" fill="url(#paperWarm)" stroke="#C4A276" stroke-width="1.5" />
        <ellipse cx="7" cy="13" rx="7" ry="12.5" fill="#FCF4E7" stroke="#C4A276" stroke-width="1.4" />
        <ellipse cx="85" cy="13" rx="7" ry="12.5" fill="#F2E3CC" stroke="#C4A276" stroke-width="1.4" />
        <path d="M18 13 C26 7 38 7 46 13" stroke="#D0B48D" stroke-width="1.3" fill="none" />
        <rect x="18" y="5" width="56" height="2.6" rx="1.3" fill="#E4CFAE" opacity="0.7" />
      </g>

      <!-- 抽取时升起的纸条（C2.2）：初始隐藏在瓶内下方，随 drawing 沿预留空间上浮 -->
      <g transform="translate(103 96) rotate(-2)">
        <g class="lifted-slip">
          <rect width="34" height="96" rx="17" fill="url(#paperLight)" stroke="#C4A276" stroke-width="1.5" />
          <ellipse cx="17" cy="7" rx="17" ry="8.5" fill="#FDF7EC" stroke="#C4A276" stroke-width="1.4" />
          <path d="M7 7 C9 0 24 -1 29 6" stroke="#D0B48D" stroke-width="1.3" fill="none" />
          <ellipse cx="17" cy="89" rx="17" ry="9.5" fill="#F3E4CD" stroke="#C4A276" stroke-width="1.4" />
          <rect x="10" y="14" width="4.5" height="70" rx="2.2" fill="#DEC7A5" opacity="0.8" />
        </g>
      </g>
    </g>

    <!-- 玻璃前层光泽 -->
    <use href="#bottleShape" fill="url(#bottleSheen)" />
    <!-- 左肩竖向高光 -->
    <path
      d="M58 172 C52 200 52 246 59 286"
      stroke="#FFFFFF"
      stroke-width="7"
      stroke-linecap="round"
      opacity="0.5"
    />
    <!-- 右缘反光 -->
    <path
      d="M190 176 C196 202 196 244 190 280"
      stroke="#FFFFFF"
      stroke-width="3"
      stroke-linecap="round"
      opacity="0.35"
    />
    <!-- 瓶身轮廓 -->
    <use href="#bottleShape" stroke="#D8BE99" stroke-width="1.8" opacity="0.85" />

    <!-- 瓶口环 -->
    <ellipse cx="120" cy="56" rx="28" ry="8" fill="#F8EEDD" stroke="#CFB28C" stroke-width="1.4" />
    <path d="M97 56 C104 52 136 52 143 56" stroke="#FFFFFF" stroke-width="2" fill="none" opacity="0.7" />

    <!-- 软木塞 -->
    <g class="bottle-cork">
      <rect x="96" y="18" width="48" height="30" rx="8" fill="#E4CCA9" stroke="#C9AC81" stroke-width="1.2" />
      <rect x="100" y="24" width="40" height="2.4" rx="1.2" fill="#CDAE86" opacity="0.65" />
      <rect x="100" y="32" width="40" height="2.4" rx="1.2" fill="#CDAE86" opacity="0.5" />
      <rect x="100" y="40" width="40" height="2.4" rx="1.2" fill="#CDAE86" opacity="0.65" />
      <rect x="92" y="47" width="56" height="10" rx="5" fill="#D9BE98" stroke="#C9AC81" stroke-width="1.1" />
    </g>
  </svg>
</template>

<style scoped>
.bottle-svg {
  display: block;
  width: 100%;
  height: auto;
}

/* C2.2 抽取动画：只做位移与淡入淡出，不做旋转/闪烁/弹跳 */
.bottle-cork {
  transition:
    transform 220ms ease,
    opacity 200ms ease;
}

.lifted-slip {
  opacity: 0;
  transform: translateY(76px);
  transition:
    transform 270ms cubic-bezier(0.22, 0.61, 0.36, 1),
    opacity 200ms ease;
}

.bottle-svg.is-drawing .bottle-cork {
  transform: translateY(-7px);
  opacity: 0.3;
}

.bottle-svg.is-drawing .lifted-slip {
  opacity: 1;
  transform: translateY(0);
}

@media (prefers-reduced-motion: reduce) {
  .bottle-cork,
  .lifted-slip {
    transition: none;
  }
}
</style>
