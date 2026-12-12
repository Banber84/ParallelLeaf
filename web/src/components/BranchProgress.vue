<!-- @contributor QiHao -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Job } from '../api/jobs'
import { t } from '../i18n/messages'
import LeafBlade from './LeafBlade.vue'

const props = defineProps<{ job: Job; paused: boolean }>()
const total = computed(() => props.job.total && props.job.total > 0 ? props.job.total : undefined)
const done = computed(() => Math.max(0, Math.min(props.job.completed, total.value ?? 0)))
const ratio = computed(() => total.value ? done.value / total.value : 0)
const percent = computed(() => ratio.value === 1 ? 100 : Math.min(99, Math.round(ratio.value * 100)))
const caption = computed(() => total.value
  ? t('已翻译 {done} / {total} 段', { done: done.value, total: total.value })
  : undefined)
const active = computed(() => !props.paused && ['pending', 'running'].includes(props.job.status))

function ease(value: number) {
  const x = Math.min(1, Math.max(0, value))
  return x * x * (3 - 2 * x)
}

// 数字直接显示接口结果，枝条只在两次已确认的进度之间平滑生长。
const growth = ref(ratio.value)
watch(ratio, (next, _, cleanup) => {
  const start = growth.value
  if (next <= start || props.job.status === 'failed' || !window.matchMedia?.('(prefers-reduced-motion: no-preference)').matches) {
    growth.value = next
    return
  }
  const begin = performance.now()
  const duration = 350 + 600 * (next - start)
  let frame: number
  function tick(now: number) {
    const fraction = (now - begin) / duration
    growth.value = start + (next - start) * ease(fraction)
    if (fraction < 1) frame = requestAnimationFrame(tick)
  }
  frame = requestAnimationFrame(tick)
  cleanup(() => cancelAnimationFrame(frame))
})

// 主枝、叶柄和进度标记共用同一条曲线。
function point(u: number) {
  return `${-184 + 368 * u},${34 - 66 * u + 13.3 * Math.sin(2 * Math.PI * u) - 5 * ease((u - .89) / .15)}`
}
const stem = Array.from({ length: 81 }, (_, i) => point(i / 80)).join(' ')
const leaves = [
  [64, -67], [48, 35], [60, -53], [52, 28], [62, -60],
  [50, 31], [58, -61], [51, 32], [58, -51], [48, 49],
].map(([length, angle], index) => {
  const at = .026 + index * .098
  return {
    at, angle,
    base: `translate(${point(at)}) rotate(${angle})`,
    blade: `translate(10 0) scale(${length / 600})`,
  }
})
const sprouts = computed(() => leaves.map(leaf => {
  const size = ease((growth.value - leaf.at) / .09)
  const turn = (leaf.angle < 0 ? 1 : -1) * (1 - size) * 14
  return { ...leaf, size, open: `rotate(${turn}) scale(${size} ${size * size})` }
}))
</script>

<template>
  <div class="branch-progress" :class="{ active }" role="progressbar" :aria-label="t('翻译进度')"
    :aria-valuemax="total" :aria-valuenow="total ? done : undefined" :aria-valuetext="caption">
    <svg viewBox="-210 -104 420 192" aria-hidden="true" stroke-linecap="round">
      <polyline :points="stem" fill="none" stroke="var(--line)" stroke-width="2" />
      <polyline :points="stem" fill="none" stroke="var(--green)" stroke-width="3.8"
        pathLength="1" stroke-dasharray="1" :stroke-dashoffset="1 - growth" />
      <g v-for="(leaf, index) in sprouts" :key="index" :transform="leaf.base">
        <g v-if="leaf.size < 1" :opacity="1 - leaf.size" color="var(--soft)" fill="var(--line)">
          <path d="M0 0H11" stroke="var(--line)" stroke-width="1.7" />
          <LeafBlade :transform="leaf.blade" />
        </g>
        <g v-if="leaf.size > 0" :transform="leaf.open">
          <g class="sprout" :class="{ lower: leaf.angle > 0 }" :style="{ animationDelay: -index * .32 + 's' }">
            <path d="M0 0H11" stroke="var(--green)" stroke-width="1.7" />
            <LeafBlade :transform="leaf.blade" />
          </g>
        </g>
      </g>
      <g :transform="`translate(${point(growth)})`">
        <g v-if="job.status === 'succeeded' && growth >= 1" class="check">
          <circle r="11" fill="var(--green)" stroke="var(--surface)" stroke-width="2" />
          <path d="M-4.5 0L-1 3.5L5 -3.5" fill="none" stroke="var(--on-green)" stroke-width="2" />
        </g>
        <g v-else :fill="job.status === 'failed' ? 'var(--error)' : 'var(--bud)'">
          <circle class="halo" r="11" opacity=".2" />
          <circle r="6.5" stroke="var(--surface)" stroke-width="1.6" />
        </g>
      </g>
    </svg>
    <div v-if="total" class="figures">
      <span>{{ caption }}</span>
      <span class="percent">{{ percent }}%</span>
    </div>
  </div>
</template>

<style scoped>
.branch-progress { --bud: #e2b45c; margin-top: 12px; }
[data-theme="dark"] .branch-progress { --bud: #f2ca7a; }
svg { display: block; width: min(100%, 480px); margin: 0 auto 14px; }
.sprout { color: var(--leaf-light); fill: var(--leaf-dark); }
.sprout.lower { color: var(--leaf-dark); fill: var(--green); }
.figures { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.percent { color: var(--green); font-family: var(--serif); font-size: 1.5rem; line-height: 1.2; }
@media (prefers-reduced-motion: no-preference) {
  .active .sprout { animation: sway 3.6s ease-in-out infinite alternate; }
  .active .halo { animation: pulse 1.5s ease-in-out infinite alternate; }
  .check { animation: bloom .25s ease-out; }
}
@keyframes sway { from { transform: rotate(-2deg); } to { transform: rotate(2deg); } }
@keyframes pulse { from { opacity: .12; transform: scale(.88); } to { opacity: .34; transform: scale(1.1); } }
@keyframes bloom { from { transform: scale(.45); } to { transform: scale(1); } }
</style>
