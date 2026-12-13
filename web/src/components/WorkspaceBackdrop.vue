<!-- @contributor QiHao -->
<script setup lang="ts">
import { computed, inject, nextTick, onScopeDispose, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useShelfTree } from '../composables/useShelfTree'
import { returningToUpload } from '../composables/useJobLeafTransition'
import HistoryTree from './HistoryTree.vue'
import WritingLeaf from './WritingLeaf.vue'

const emit = defineEmits<{ assigned: [jobId: string, branch: number] }>()
const route = useRoute()
const { branches, colored, trashed, nextBranch, markCreated, ensureLoaded } = useShelfTree()
const upload = computed(() => route.path === '/jobs/new')
const waitingForLeaf = inject(returningToUpload)
const showDraft = computed(() => upload.value && !waitingForLeaf?.value)
const withTree = computed(() => upload.value || route.name === 'settings' || route.name === 'account')
const artwork = ref<HTMLElement>()
const departure = ref<{ left: string; top: string; width: string }>()
const preparing = ref(false)
const carrying = ref('')
const created = ref('')
const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')
const effects: Animation[] = []
let branch = 0

watch(withTree, visible => { if (visible) void ensureLoaded() }, { immediate: true })

function reset() {
  preparing.value = false
  departure.value = undefined
  carrying.value = ''
  created.value = ''
  for (const effect of effects) effect.cancel()
  effects.length = 0
}
function prepare() {
  preparing.value = true
}
function accept(jobId: string, reused: boolean) {
  if (!reused) created.value = jobId
  const assigned = reused ? branches.value.get(jobId) : markCreated(jobId)
  if (assigned !== undefined) emit('assigned', jobId, assigned)
}
function isEntering(jobId: string) {
  return created.value === jobId && carrying.value === jobId
}

function play(el: Element, frames: Keyframe[], duration: number, delay = 0, fill: FillMode = 'both') {
  const effect = el.animate(frames, { duration, delay, fill, easing: 'cubic-bezier(.32,.04,.22,1)' })
  effects.push(effect)
  return effect
}

// 将树冠、空叶和进度区的不同 SVG 坐标统一到空叶画布。叶片以中心为原点，钢笔以笔尖为原点。
function pose(el: SVGGraphicsElement, inverse: DOMMatrix) {
  const screen = el.getScreenCTM()
  if (!screen) return
  const { a, b, c, d, e, f } = inverse.multiply(screen)
  return { x: e, y: f, angle: Math.atan2(b, a) * 180 / Math.PI, sx: Math.hypot(a, b), sy: Math.hypot(c, d) }
}
function fly(el: SVGGElement, other: SVGGraphicsElement, arriving = false) {
  const canvas = el.ownerSVGElement?.getScreenCTM()?.inverse()
  if (!canvas) return
  const local = pose(el, canvas)
  const remote = pose(other, canvas)
  if (!local || !remote) return
  const [start, end] = arriving ? [remote, local] : [local, remote]
  const turn = (end.angle - start.angle + 540) % 360 - 180
  function frame(t: number, lift: number, tilt: number) {
    const x = start.x + (end.x - start.x) * t
    const y = start.y + (end.y - start.y) * t - lift
    const angle = start.angle + turn * t + tilt
    const sx = start.sx + (end.sx - start.sx) * t
    const sy = start.sy + (end.sy - start.sy) * t
    return { transform: `translate(${x}px,${y}px) rotate(${angle}deg) scale(${sx},${sy})` }
  }
  return play(el, [frame(0, 0, 0), frame(.48, arriving ? 98 : 55, arriving ? -18 : 9),
    frame(.8, 24, -4), frame(1, 0, 0)], arriving ? 1100 : 850)
}
function twig() {
  return document.querySelector<SVGGElement>(`.history-tree .tree-leaf[data-branch="${branch}"] .blade-center`)
}
function parts() {
  const leaf = artwork.value?.querySelector<SVGGElement>('.writing-blade')
  const pen = artwork.value?.querySelector<SVGGElement>('.pen')
  if (reduced?.matches || !leaf?.getScreenCTM || !leaf.animate || !pen) return
  return { leaf, pen }
}

function unfold() {
  const draft = parts()
  const source = twig()
  if (!draft || !source) return
  fly(draft.leaf, source, true)
  // WebKit 可能把 SVG 的 transform 属性读成 none。外层始终定位笔尖，内层只做相对位移。
  const body = draft.pen.querySelector('.pen-body')
  if (body) play(body, [
    { opacity: 0, transform: 'translate(112px,-45px) rotate(23deg) scale(.67)' },
    { opacity: 1, transform: 'translate(-12px,-3px) rotate(-4deg) scale(1.034)' },
    { opacity: 1, transform: 'none' },
  ], 660, 500, 'backwards')
}

// 创建响应只提供任务编号，等详情实际挂载后再确定笔尖应落在空白处还是已有笔迹末端。
async function land(jobId: string) {
  await nextTick()
  if (carrying.value !== jobId) return
  const draft = parts()
  if (!draft || !artwork.value) return reset()
  const target = document.querySelector<SVGSVGElement>('.branch-progress .writing-leaf')
  const blade = target?.querySelector<SVGGElement>('.writing-blade')
  const pen = target?.querySelector<SVGGElement>('.pen')
  if (target && blade) {
    fly(draft.leaf, blade)
    if (pen) fly(draft.pen, pen)
    else play(draft.pen, [{ opacity: 1 }, { opacity: 0 }], 360)
    play(target, [{ opacity: 0 }, { opacity: 1 }], 160, 735)
    play(artwork.value, [{ opacity: 1 }, { opacity: 0 }], 160, 735).finished.then(reset, () => {})
  } else {
    // 已完成的重复上传或不可访问的任务没有进度区，直接让出正文。
    play(draft.pen, [{ opacity: 1 }, { opacity: 0 }], 250)
    play(artwork.value, [{ opacity: 1 }, {
      opacity: 0, transform: 'translate(-26vw,-23vh) scale(1.55) rotate(15deg)', filter: 'blur(9px)',
    }], 560).finished.then(reset, () => {})
  }
}
defineExpose({ prepare, accept, reset, land, isEntering })

watch(() => route.path, (path, previous) => {
  if (previous === '/jobs/new' && artwork.value && parts()) {
    // 在上传框卸载前记录屏幕位置。移到 body 后仍使用同一张画布，避免换页时跳回右下角。
    const { left, top, width } = artwork.value.getBoundingClientRect()
    departure.value = { left: left + 'px', top: top + 'px', width: width + 'px' }
    preparing.value = false
    if (route.params.jobId && route.name !== 'preview') {
      carrying.value = String(route.params.jobId)
      return
    }
    if (path === '/jobs' || withTree.value) {
      carrying.value = 'shelf'
      nextTick(() => {
        const draft = parts()
        const destination = twig()
        if (carrying.value !== 'shelf') return
        if (!draft || !destination) return reset()
        play(draft.pen, [{ opacity: 1 }, { opacity: 0 }], 310)
        const motion = fly(draft.leaf, destination)
        if (!motion) return reset()
        motion.finished.then(reset, () => {})
      })
      return
    }
  }
  reset()
}, { immediate: true, flush: 'sync' })

watch(showDraft, visible => {
  if (!visible) return
  branch = nextBranch.value
  nextTick(() => { if (showDraft.value) unfold() })
}, { immediate: true, flush: 'post' })

window.addEventListener('resize', reset)
reduced?.addEventListener?.('change', reset)
onScopeDispose(() => {
  window.removeEventListener('resize', reset)
  reduced?.removeEventListener?.('change', reset)
  reset()
})
</script>

<template>
  <HistoryTree v-if="withTree" :branches="branches" :colored="colored" :trashed="trashed"
    :background="showDraft ? 'draft' : 'tree'" />
  <Teleport defer :to="upload ? '.draft-slot' : 'body'">
    <div v-if="showDraft || carrying" ref="artwork" class="draft-art" :style="departure"
      :class="{ preparing, carrying: !!carrying }" aria-hidden="true">
      <WritingLeaf draft />
    </div>
  </Teleport>
</template>

<style scoped>
.draft-art {
  width: 100%;
  pointer-events: none;
  user-select: none;
}
.draft-art.carrying { position: fixed; z-index: 3; }
.draft-art svg { width: 100%; }
@media (prefers-reduced-motion: no-preference) {
  .preparing :deep(.pen-body) { animation: ready .52s ease-in-out infinite alternate; }
}
@keyframes ready { to { transform: translateY(-10px) rotate(-5deg); } }
</style>
