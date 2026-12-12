<!-- @contributor QiHao -->
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import type { Job } from '../api/jobs'
import { t } from '../i18n/messages'
import WritingLeaf from './WritingLeaf.vue'

const props = defineProps<{ job: Job; paused: boolean; starting?: boolean }>()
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

// 数字直接显示接口结果，笔尖只在两次已确认的进度之间书写。
const inkRatio = computed(() => props.starting ? 0 : ratio.value)
const growth = ref(inkRatio.value)
watch([inkRatio, () => props.paused || props.job.status === 'failed'], ([next, paused], _, cleanup) => {
  const start = growth.value
  if (next <= start || paused || !window.matchMedia?.('(prefers-reduced-motion: no-preference)').matches) {
    growth.value = next
    return
  }
  const begin = performance.now()
  const duration = 450 + 650 * (next - start)
  let frame: number
  function tick(now: number) {
    const fraction = (now - begin) / duration
    growth.value = start + (next - start) * ease(fraction)
    if (fraction < 1) frame = requestAnimationFrame(tick)
  }
  frame = requestAnimationFrame(tick)
  cleanup(() => cancelAnimationFrame(frame))
})
</script>

<template>
  <div class="branch-progress" :class="{ active }" role="progressbar" :aria-label="t('翻译进度')"
    :aria-valuemax="total" :aria-valuenow="total ? done : undefined" :aria-valuetext="caption">
    <WritingLeaf :progress="growth" :complete="job.status === 'succeeded' && growth >= 1" />
    <div v-if="total" class="figures">
      <span>{{ caption }}</span>
      <span class="percent">{{ percent }}%</span>
    </div>
  </div>
</template>

<style scoped>
.branch-progress { margin-top: 12px; }
.writing-leaf { width: min(100%, 610px); margin: 0 auto 14px; }
.figures { display: flex; justify-content: space-between; align-items: baseline; gap: 12px; color: var(--muted); font-variant-numeric: tabular-nums; }
.percent { color: var(--green); font-family: var(--serif); font-size: 1.5rem; line-height: 1.2; }
</style>
