<!-- @contributor QiHao -->
<script setup lang="ts">
import { computed, ref, useId } from 'vue'

const props = withDefaults(defineProps<{
  draft?: boolean
  progress?: number
  complete?: boolean
}>(), { progress: 0 })
const id = useId()
const ink = ref<SVGPathElement>()
const length = computed(() => ink.value?.getTotalLength?.() ?? 0)
// 笔尖与笔迹共用一条连续的手写路径，经过字母的回环时也沿原线移动。
const pen = computed(() => {
  if (props.draft) return 'translate(406 168) rotate(43) scale(1.19)'
  const t = props.progress
  const point = length.value && ink.value?.getPointAtLength(t * length.value)
  const { x, y } = point || { x: 89 + 424 * t, y: -15 }
  return `translate(${x} ${y}) rotate(${35 + 3 * Math.sin(t * 56)}) scale(1.06)`
})
</script>

<template>
  <svg class="writing-leaf" :viewBox="draft ? '-35 -295 700 624' : '-22 -194 644 330'"
    aria-hidden="true" focusable="false" stroke-linecap="round" stroke-linejoin="round">
    <defs>
      <linearGradient :id="id + '-paper'" x1="0" y1="0" x2=".24" y2="1">
        <stop stop-color="var(--leaf-face)" />
        <stop offset="1" stop-color="var(--leaf-back)" />
      </linearGradient>
      <linearGradient :id="id + '-barrel'">
        <stop stop-color="#174738" /><stop offset=".28" stop-color="#418467" />
        <stop offset=".43" stop-color="#316b53" /><stop offset=".8" stop-color="#113e36" />
        <stop offset="1" stop-color="#0b2c28" />
      </linearGradient>
      <linearGradient :id="id + '-brass'">
        <stop stop-color="#bb8545" /><stop offset=".33" stop-color="#ffe4a0" />
        <stop offset=".62" stop-color="#e7b768" /><stop offset="1" stop-color="#94602f" />
      </linearGradient>
    </defs>
    <g class="writing-blade" :transform="draft ? 'translate(300 0) rotate(-33)' : 'translate(300 0)'">
      <g transform="translate(-300 0)">
        <path d="M0 0C126-15 169-186 403-95C478-66 542-21 600 0C460 15 399 177 186 90C99 54 61 23 0 0Z"
          :fill="`url(#${id}-paper)`" stroke="var(--rim)" stroke-width="2.5" />
        <path fill="var(--rim)" opacity=".36" d="M1 0C138-16 159-166 375-105C174-141 141-4 1 0Z" />
        <path fill="var(--rim)" opacity=".57" d="M600 0C457 18 395 168 186 90C388 144 447 0 600 0Z" />
        <g stroke="var(--rim)" fill="none" stroke-width="2" opacity=".55">
          <path d="M-10 6Q18-8 78 0M526 0Q573-8 598 0M55-1Q105-19 147-51M45-2Q89 8 133 42
            M561-3Q501-14 471-46M556-3Q500 6 458 38" />
          <path d="M167-52Q189-76 243-94M178 63Q217 85 285 87" />
        </g>
        <!-- ParallelLeaf 的连笔字形。用归一化长度裁出已确认的翻译进度。 -->
        <path v-if="!draft" ref="ink" class="ink" pathLength="1" stroke-dasharray="1"
          :stroke-dashoffset="1 - progress" :opacity="progress ? 1 : 0"
          fill="none" stroke="var(--script)" stroke-width="4.3"
          d="M89-15C101-33 153-51 159-24C165-4 133 5 121-4Q130-23 132-31
            L107 28Q117 5 123-3Q122 22 159 4
            C156-10 136 6 139 18C143 33 159 4 161-2Q149 33 172 10
            C188-8 178-12 177-4Q175 2 189 0C196 0 178 26 193 21Q198 20 219 4
            C216-10 196 6 199 18C203 33 219 4 221-2Q209 34 237 6
            C269-29 262-55 247-24C234 2 218 46 254 11
            C292-29 285-57 269-23C252 12 247 38 273 14
            C294-6 282-7 274 2C260 20 274 36 299 6
            C335-36 323-48 310-21C290 19 289 34 324 7
            C380-39 353-55 343-22C336 3 337 30 316 26C298 23 310 12 326 18
            C349 28 362 27 378 8C396-14 366-1 370 16C372 28 389 20 411 4
            C408-10 388 6 391 18C395 33 411 4 413-3Q399 35 426 8
            C467-32 451-54 437-19C427 6 408 63 426 45C445 24 403 1 452 7
            Q472 8 513-5" />
        <g v-if="complete" class="check" transform="translate(520 -5)">
          <circle r="19" fill="var(--green)" stroke="var(--surface)" stroke-width="3" />
          <path d="M-8 0L-2 6L9-6" stroke="var(--on-green)" stroke-width="4" fill="none" />
        </g>
      </g>
    </g>
    <Transition name="lift">
      <g v-if="!complete" class="pen" :transform="pen">
        <g class="pen-body" :fill="`url(#${id}-brass)`" stroke="#74552c" stroke-width=".85">
          <path d="M0 0L-11-25L-6-35H6L11-25Z" />
          <path d="M0 0V-18" stroke="#635030" stroke-width="1.5" /><circle cy="-18" r="1.9" fill="#173a31" />
          <path :fill="`url(#${id}-barrel)`" stroke="#164738"
            d="M-9-31Q-8-50-13-72L-12-165Q-11-177 0-179Q11-177 12-165L13-72Q8-50 9-31Z" />
          <rect x="-10" y="-36" width="20" height="5" rx="1.5" />
          <rect x="-13.5" y="-78" width="27" height="7" rx="1.5" />
          <rect x="-13.5" y="-83" width="27" height="2.5" rx="1" />
          <rect x="-12" y="-167" width="24" height="4" rx="1.5" />
          <path d="M3-164H9L7-114Q10-109 5-107Q0-108 3-114Z" />
          <path d="M-6-157L-7-92" stroke="#c8e5bf" stroke-width="2" opacity=".48" />
        </g>
      </g>
    </Transition>
  </svg>
</template>

<style scoped>
.writing-leaf {
  --leaf-face: #f2f6de;
  --leaf-back: #d3e8bf;
  --rim: #6b9b67;
  --script: #225e45;
  display: block;
  overflow: visible;
}
[data-theme="dark"] .writing-leaf {
  --leaf-face: #365747;
  --leaf-back: #203d33;
  --rim: #8bbb8c;
  --script: #e4f1cf;
}
.pen { filter: drop-shadow(3px 5px 3px #163a3029); }
@media (prefers-reduced-motion: no-preference) {
  .active .pen-body { animation: poise 2.4s ease-in-out infinite alternate; }
  .lift-leave-active { transition: opacity .25s, translate .28s ease-out; }
  .lift-leave-to { opacity: 0; translate: 24px -32px; }
  .check { animation: finish .3s ease-out .08s both; }
}
@keyframes poise { from { transform: rotate(-1deg); } to { transform: rotate(1.25deg); } }
@keyframes finish { from { opacity: 0; } }
</style>
