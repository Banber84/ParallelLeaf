<!-- @contributor QiHao -->
<script lang="ts">
// 每组坐标依次为叶柄根部和叶尖。着色次序交错分布在树冠两侧。
const leaves = [
  [167, 194, 117, 128], [342, 211, 405, 155], [279, 115, 225, 52],
  [147, 269, 87, 319], [373, 275, 392, 227], [295, 73, 363, 42],
  [221, 119, 147, 78], [426, 154, 491, 125], [76, 216, 12, 189],
  [236, 268, 182, 300], [326, 128, 378, 66], [344, 280, 367, 349],
  [97, 157, 46, 118], [315, 229, 314, 169], [230, 170, 196, 124],
  [446, 239, 511, 232], [158, 140, 114, 79], [282, 128, 329, 79],
  [103, 277, 38, 271], [434, 178, 501, 166], [179, 305, 118, 343],
  [365, 152, 426, 113], [199, 248, 144, 240], [275, 66, 249, 14],
  [391, 290, 435, 342], [124, 182, 59, 178], [226, 143, 246, 101],
  [392, 183, 440, 198], [290, 207, 249, 163], [139, 219, 94, 245],
  [368, 118, 415, 82], [277, 296, 329, 244], [160, 162, 168, 110],
  [129, 218, 77, 192], [407, 263, 474, 277], [281, 94, 297, 12],
  [250, 264, 201, 207], [327, 218, 348, 158], [154, 268, 114, 255],
  [442, 132, 462, 79], [223, 318, 193, 376], [297, 151, 325, 112],
  [96, 216, 35, 248], [412, 260, 450, 207], [216, 109, 204, 43],
  [356, 204, 411, 215], [168, 196, 191, 141], [408, 298, 486, 307],
].map(([x, y, tipX, tipY], index) => {
  const angle = Math.atan2(tipY - y, tipX - x) * 180 / Math.PI
  const scale = Math.hypot(tipX - x, tipY - y) / 600
  return {
    x, y, tone: index % 5,
    // 叶片从叶柄后 70 处开始，飞行时以叶片中心为旋转原点。
    center: { x: x + (tipX - x) * 335 / 600, y: y + (tipY - y) * 335 / 600, angle, scale, flat: 1 },
    transform: `rotate(${angle}) scale(${scale})`,
  }
})
export const branchCount = leaves.length
// 地面位置跟随同一份会话书架。返回时保留中间的空位，其他落叶无需重新排列。
const groundByShelf = new WeakMap<ReadonlyMap<string, number>, Map<string, number>>()
</script>

<script setup lang="ts">
import { computed, ref, shallowReactive, watch } from 'vue'
import LeafBlade from './LeafBlade.vue'

export type LeafMotion = { jobId: string; phase: 'falling' | 'returning' | 'fading' }
const props = defineProps<{
  branches: ReadonlyMap<string, number>
  colored: ReadonlySet<number>
  highlighted?: number
  trashed: ReadonlySet<string>
  motion?: LeafMotion
  background?: 'tree' | 'draft'
}>()
const tree = ref<SVGSVGElement>()

// 先铺开一层，再交错叠放。只回收空位，避免恢复其中一本时其余落叶跟着移动。
const places = [
  [199, 425, -12], [398, 419, 13], [112, 440, 188], [341, 442, 168],
  [462, 400, -16], [258, 440, 9], [463, 438, 187], [51, 444, -8],
  [157, 446, -4], [366, 402, 174], [297, 429, -9], [490, 421, 171],
]
function ground(slot: number) {
  const [x, y, angle] = places[slot % places.length]
  const layer = Math.floor(slot / places.length)
  return {
    x: x + Math.sin(layer * 4) * 18, y: y - (layer * 7 % 18),
    angle: angle + Math.sin(layer * 5) * 19, scale: .111 - slot % 3 * .007, flat: .65,
  }
}

type Pose = ReturnType<typeof ground>
type Drop = {
  jobId: string
  phase: LeafMotion['phase'] | 'ground'
  slot: number
  branch: number
  style: Record<string, string>
  element?: SVGGElement
}
const drops = shallowReactive(new Map<string, Drop>())
const arriving = computed(() => new Set([...drops.values()]
  .filter(drop => drop.phase === 'returning').map(drop => drop.branch)))
const slots = groundByShelf.get(props.branches) ?? new Map<string, number>()
groundByShelf.set(props.branches, slots)
for (const id of slots.keys()) if (!props.trashed.has(id)) slots.delete(id)
const occupied = new Set(slots.values())
let nextSlot = 0
function groundSlot(jobId: string) {
  const saved = slots.get(jobId)
  if (saved !== undefined) return saved
  while (occupied.has(nextSlot)) nextSlot++
  occupied.add(nextSlot)
  slots.set(jobId, nextSlot)
  return nextSlot
}

function position({ x, y }: Pose) {
  return `${x}px ${y}px`
}
function tilt({ angle, scale, flat }: Pick<Pose, 'angle' | 'scale' | 'flat'>, sway = 0) {
  return `translateX(${sway}px) rotate(${angle}deg) scale(${scale}, ${scale * flat})`
}

// 高亮时移入或飞行中撤销，都从叶片当前的位置、缩放和倾角接着飞。
function currentPose(element?: SVGGElement | null) {
  if (!element) return
  const svg = element.ownerSVGElement?.getScreenCTM?.()
  const leaf = element.getScreenCTM?.()
  if (!svg || !leaf) return
  const { a, b, c, d, e, f } = svg.inverse().multiply(leaf)
  const scale = Math.hypot(a, b)
  const { color, fill } = getComputedStyle(element)
  return { x: e, y: f, angle: Math.atan2(b, a) * 180 / Math.PI, scale, flat: Math.hypot(c, d) / scale, color, fill }
}

// 整段位移连续进行，左右摆动和翻转单独插值，以免每次转向时停止下落。
function flight(top: Pose, bottom: Pose) {
  const distance = Math.hypot(bottom.x - top.x, bottom.y - top.y)
  const sway = Math.min(distance / 4, 54) * (top.x < 260 ? 1 : -1)
  const turn = (bottom.angle - top.angle + 540) % 360 - 180
  function pose(t: number, drift: number, rotation: number, flat: number) {
    const angle = top.angle + turn * t + rotation
    const scale = top.scale + (bottom.scale - top.scale) * t
    return tilt({ angle, scale, flat }, sway * drift)
  }
  return {
    '--from': position(top), '--to': position(bottom),
    '--top': tilt(top), '--sway': pose(.22, 1, 34, .56), '--turn': pose(.53, -.65, -32, .96),
    '--drift': pose(.81, .58, 23, .45), '--bottom': pose(1, 0, 0, bottom.flat),
    '--duration': Math.min(2.1, .35 + distance / 135) + 's',
  }
}

function remove(drop: Drop) {
  drops.delete(drop.jobId)
  slots.delete(drop.jobId)
  occupied.delete(drop.slot)
  nextSlot = Math.min(nextSlot, drop.slot)
}
function place(jobId: string, phase: Drop['phase']) {
  const previous = drops.get(jobId)
  const slot = groundSlot(jobId)
  const branch = props.branches.get(jobId) ?? previous?.branch ?? 0
  const bottom = ground(slot)
  const top = leaves[branch].center
  const current = phase === 'ground' || previous?.phase === 'ground' ? undefined : currentPose(
    previous?.element ?? tree.value?.querySelector<SVGGElement>(`.tree-leaf[data-branch="${branch}"] .blade-center`))
  const style: Record<string, string> = { '--to': position(bottom), '--bottom': tilt(bottom) }
  if (phase === 'falling') {
    Object.assign(style, flight(current ?? top, bottom))
    if (current) Object.assign(style, { color: current.color, fill: current.fill })
  } else if (phase === 'returning') {
    Object.assign(style, flight(top, current ?? bottom))
    if (current) Object.assign(style, { '--sun': current.color, '--shadow': current.fill })
  } else if (phase === 'fading' && current) {
    Object.assign(style, {
      '--from': position(current), '--top': tilt(current), '--start-color': current.color, '--start-fill': current.fill,
    })
  }
  drops.set(jobId, { jobId, phase, slot, branch, style })
}

// 页面初次打开、分页核对和其他标签页的同步只还原静态位置。
for (const id of props.trashed) place(id, 'ground')
watch([() => props.trashed, () => props.motion], ([ids, action], [previous, last]) => {
  const motion = action === last || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? undefined : action
  for (const id of ids) {
    if (!previous.has(id)) place(id, motion?.jobId === id && motion.phase === 'falling' ? 'falling' : 'ground')
  }
  for (const id of previous) {
    if (ids.has(id)) continue
    const drop = drops.get(id)
    if (!drop) continue
    if (motion?.jobId === id && motion.phase !== 'falling') place(id, motion.phase)
    else remove(drop)
  }
})

function finish(drop: Drop) {
  if (drops.get(drop.jobId) !== drop) return
  if (drop.phase === 'falling') place(drop.jobId, 'ground')
  else if (drop.phase !== 'ground') remove(drop)
}
</script>

<template>
  <!-- 将背景移出页面进场动画的变换坐标系，滚动长列表时仍锚定窗口右下角。 -->
  <Teleport to="body">
    <svg ref="tree" class="history-tree" :data-background="background" viewBox="0 0 520 464"
      aria-hidden="true" focusable="false">
      <path class="hill" d="M0 464C119 405 221 397 348 409Q445 414 520 391V464Z" />
      <path class="hill" d="M0 464C156 416 370 439 520 369V464Z" />
      <g class="wood">
        <path d="M262 428C325 403 246 366 273 277C289 224 303 213 281 154Q264 112 295 73
          C269 121 286 139 297 169C328 251 245 292 317 397Q325 412 357 417Q312 411 262 428Z" />
        <path d="M278 305C251 263 217 267 177 242Q138 213 76 216
          Q144 209 179 235C212 256 259 251 281 285Z" />
        <path d="M276 332Q260 319 222 318Q191 317 178 305
          C211 324 246 300 276 322Z" />
        <path d="M293 225C281 198 245 198 230 159C224 144 226 125 216 109
          C231 118 219 159 265 185Q282 193 295 204Z" />
        <path d="M278 276C305 221 326 212 373 192Q420 173 442 132
          Q425 176 374 197C335 214 304 227 278 298Z" />
        <path d="M275 324C308 264 386 291 446 239C399 291 301 274 277 345Z" />
        <path d="M283 154C311 146 328 111 368 118
          C330 115 310 151 287 162Z" />
        <path d="M207 256C166 222 158 194 158 138
          C166 218 183 224 219 257Z" />
      </g>
      <path class="grain" d="M307 410C307 382 271 346 279 296C262 349 303 376 292 414Z" />
      <g class="twigs" fill="none" stroke-linecap="round">
        <path d="M169 198Q149 163 97 157 M166 196Q146 179 124 182
          M214 255C174 257 165 275 103 277 M245 181Q236 177 230 170
          M279 115Q286 94 275 66 M351 205Q364 183 365 152
          M319 229Q326 222 327 218 M386 188Q411 174 434 178
          M342 281Q392 282 413 300" />
      </g>
      <g v-for="(leaf, index) in leaves" :key="index" class="tree-leaf" :data-branch="index"
        :class="{ colored: colored.has(index), highlighted: highlighted === index }" :data-tone="leaf.tone"
        :transform="`translate(${leaf.x} ${leaf.y}) ${leaf.transform}`">
        <path class="petiole" d="M-8 0H82" />
        <g transform="translate(335 0)">
          <g class="blade-center">
            <LeafBlade class="branch-blade" :class="{ arriving: arriving.has(index) }" transform="translate(-265 0) scale(.884 1)" />
          </g>
        </g>
      </g>
      <g v-for="drop in drops.values()" :key="drop.jobId + drop.phase"
        :ref="el => drop.element = el as SVGGElement" class="colored" :data-branch="branches.get(drop.jobId) ?? drop.branch"
        :class="drop.phase + '-leaf'" :data-tone="leaves[drop.branch].tone" :data-place="drop.slot % 3"
        :style="drop.style" @animationend.self="finish(drop)" @animationcancel.self="finish(drop)">
        <LeafBlade transform="translate(-265 0) scale(.884 1)" />
      </g>
    </svg>
  </Teleport>
</template>

<style scoped>
.history-tree {
  --wood: #abb8a1;
  --pale: #e1e6da;
  --shade: #ced7c6;
  position: fixed;
  z-index: -1;
  right: 0;
  bottom: 0;
  width: var(--tree-width);
  pointer-events: none;
  user-select: none;
}
[data-theme="dark"] .history-tree {
  --wood: #43594a;
  --pale: #304237;
  --shade: #26392f;
}
.history-tree[data-background] { z-index: -2; }
.history-tree[data-background="draft"] { opacity: .13; }
.hill { fill: var(--shade); opacity: .45; }
.wood { fill: var(--wood); }
.grain { fill: var(--shade); opacity: .55; }
.twigs { stroke: var(--wood); stroke-width: 2; }
.petiole { stroke: var(--wood); stroke-width: 14; }
.tree-leaf, .arriving { color: var(--pale); fill: var(--shade); }
.tree-leaf:nth-child(3n):not(.colored), .tree-leaf:nth-child(3n) .arriving {
  color: color-mix(in srgb, var(--pale) 78%, var(--paper));
  fill: color-mix(in srgb, var(--shade) 78%, var(--paper));
}
.colored { color: #84b776; fill: #388261; }
.colored[data-tone="1"] { color: #67ae91; fill: #23755c; }
.colored[data-tone="2"] { color: #b6ca70; fill: #729b55; }
.colored[data-tone="3"] { color: #e6c277; fill: #c88c43; }
.colored[data-tone="4"] { color: #97bf83; fill: #538f64; }
@media (min-width: 721px) {
  .history-tree { overflow: visible; }
  .history-tree:has(.highlighted) .tree-leaf.colored:not(.highlighted) { opacity: .5; }
  .tree-leaf.colored.highlighted { color: #c9f350; fill: #008752; }
  .highlighted .blade-center {
    transform: scale(1.22);
    filter: drop-shadow(0 0 10px #ecffab) drop-shadow(0 0 40px #6fb83dde);
  }
}
.colored[data-place="0"] { --sun: #e3b760; --shadow: #bd7637; }
.colored[data-place="1"] { --sun: #c2bd66; --shadow: #8c9a4b; }
.colored[data-place="2"] { --sun: #df9762; --shadow: #b86548; }
.colored.ground-leaf, .colored.fading-leaf {
  color: var(--sun);
  fill: var(--shadow);
  translate: var(--to);
  transform: var(--bottom);
}
.falling-leaf { animation: drift var(--duration) ease-in-out both; }
.returning-leaf { animation: drift calc(var(--duration) * .8) ease-in-out reverse both; }
.fading-leaf { animation: dissolve 1.25s ease-in-out both; }
@keyframes drift {
  0% { translate: var(--from); transform: var(--top); }
  25% { transform: var(--sway); }
  52% { transform: var(--turn); }
  78% { transform: var(--drift); }
  100% { translate: var(--to); transform: var(--bottom); color: var(--sun); fill: var(--shadow); }
}
@keyframes dissolve {
  0% {
    translate: var(--from, var(--to)); transform: var(--top, var(--bottom));
    color: var(--start-color, var(--sun)); fill: var(--start-fill, var(--shadow));
    filter: blur(0); opacity: 1;
  }
  42% { translate: var(--to); transform: var(--bottom); filter: blur(12px); opacity: .85; }
  100% { filter: blur(68px); opacity: 0; }
}
@media (prefers-reduced-motion: no-preference) {
  .history-tree:not([data-background]) { animation: appear .5s ease-out; }
  .history-tree[data-background] { transition: opacity .8s ease; }
  .history-tree[data-background="draft"] { animation: recede .95s ease-in-out; }
  .tree-leaf.colored { transition: color .65s, fill .65s, opacity .2s; }
  .history-tree:has(.highlighted) .tree-leaf.colored { transition-duration: .16s; }
  .blade-center { transition: transform .23s ease-out; }
}
@keyframes appear { from { opacity: 0; } }
@keyframes recede { from { opacity: 1; } }
@media (prefers-reduced-motion: reduce) {
  .falling-leaf, .returning-leaf, .fading-leaf { animation: none; }
}
</style>
