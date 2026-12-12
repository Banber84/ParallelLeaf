<!-- @contributor QiHao -->
<script setup lang="ts">
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import LeafBlade from './LeafBlade.vue'

const route = useRoute()
const frame = ref<HTMLElement>()
const stage = ref<HTMLElement>()
const blade = ref<SVGSVGElement>()
defineExpose({ frame, stage, blade })
</script>

<template>
  <!-- 曲边留在正文后面。飞行层只在书架与阅读页面之间切换时显示。 -->
  <div ref="frame" class="leaf-frame" aria-hidden="true"
    :class="{ open: route.params.jobId, full: route.name === 'preview' }">
    <svg v-for="corner in ['upper', 'lower']" :key="corner" :class="corner"
      viewBox="0 0 320 168" preserveAspectRatio="none" focusable="false">
      <path fill="var(--leaf-light)" d="M0 0H320C219 27 45 -2 0 168Z" />
      <path fill="var(--leaf-dark)" d="M0 0H288C164 23 43 5 0 147Z" />
      <path fill="var(--rail)" d="M0 0H218C146 9 43 9 0 111Z" />
      <path fill="var(--paper)" d="M0 102C40 17 119 10 220 0C106 9 36 15 0 98Z" />
    </svg>
  </div>
  <div ref="stage" class="leaf-stage" aria-hidden="true" hidden>
    <svg ref="blade" class="page-leaf" viewBox="0 -120 600 240" focusable="false"><LeafBlade /></svg>
  </div>
</template>

<style scoped>
.leaf-frame, .leaf-stage {
  position: fixed;
  inset: 0;
  overflow: hidden;
  pointer-events: none;
  user-select: none;
}
.leaf-frame { z-index: -1; left: var(--rail-width); opacity: 0; }
.leaf-frame.full { left: 0; }
.leaf-frame.open { opacity: 1; }
.leaf-frame svg { position: absolute; width: clamp(180px, 24vw, 380px); height: min(18vh, 12vw, 175px); }
.upper { left: 0; top: 0; transform-origin: top left; }
.lower { left: 100%; top: 100%; rotate: 180deg; transform-origin: top left; }
.leaf-stage {
  z-index: 4;
  --wash: color-mix(in srgb, var(--leaf-light) 60%, var(--paper));
}
[data-theme="dark"] .leaf-stage {
  --leaf-light: #7cab75;
  --leaf-dark: #285d49;
}
.page-leaf {
  position: absolute;
  left: -300px;
  top: -120px;
  width: 600px;
  height: 240px;
  overflow: visible;
}
@media (max-width: 950px) {
  .leaf-frame svg { width: 128px; height: 72px; }
}
@media (max-width: 720px) {
  .leaf-frame, .leaf-stage { display: none; }
}
</style>
