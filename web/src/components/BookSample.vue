<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import LeafMark from './LeafMark.vue'
</script>
<template>
  <figure class="sample">
    <div class="still-life" role="img" :aria-label="t('样书《The Harbor Notebook》封面，金色日轮落在港湾上')">
      <LeafMark />
      <svg class="hardcover" viewBox="0 0 210 306" aria-hidden="true">
        <path d="M0 12Q0 0 12 0H205Q210 0 210 5V299Q210 306 204 306H12Q0 306 0 294Z" fill="#0b392e" />
        <path d="M7 292H205V302H12Q5 302 7 292Z" fill="#eee9d6" />
        <path d="M0 12Q0 0 12 0H206Q210 0 210 5V292H12Q2 292 0 300Z" fill="#104636" />
        <g fill="#fff9e9" font-family="Georgia, serif" font-style="italic" font-size="34" letter-spacing="-1.3">
          <text x="30" y="56">The</text><text x="30" y="91">Harbor</text><text x="30" y="126">Notebook</text>
        </g>
        <circle cx="134" cy="181" r="16" fill="#e2b45c" />
        <path d="M0 245Q50 191 111 211T210 204V292H0Z" fill="#a9c79a" />
        <path d="M0 276C52 239 95 240 135 222S187 207 210 207V292H0Z" fill="#5c9574" />
        <path d="M0 286C77 270 126 221 210 245V292H12Q2 292 0 299Z" fill="#2e6d53" />
        <path d="M0 12Q0 0 12 0H16V292H12Q2 292 0 300Z" fill="#00251e" opacity=".32" />
        <path d="M17 1V292" stroke="#faffdc" opacity=".27" />
      </svg>
    </div>
    <figcaption>
      <span class="sample-label">{{ t('样书 · 双语预览') }}</span>
      <p lang="en">At dawn the harbor was the color of slate.</p>
      <p lang="zh-CN">拂晓时分，港湾呈现出石板般的青灰色。</p>
    </figcaption>
  </figure>
</template>
