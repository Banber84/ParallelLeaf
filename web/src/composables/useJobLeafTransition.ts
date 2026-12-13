// @contributor QiHao
import { nextTick, provide, ref, watch, type InjectionKey, type Ref } from 'vue'
import { useRouter, type RouteLocationNormalizedLoaded } from 'vue-router'
import type JobLeafScene from '../components/JobLeafScene.vue'
import { expandReader } from './expandReader'

type ShelfPosition = { jobId: string; top: number; rows: number }
export const shelfPosition: InjectionKey<() => ShelfPosition | undefined> = Symbol('shelfPosition')
export const returningToUpload: InjectionKey<Readonly<Ref<boolean>>> = Symbol('returningToUpload')
type Origin = { jobId: string; branch: string; color: string; fill: string; position?: ShelfPosition }
type Flight = {
  reverse: boolean
  switchingReader: boolean
  leaving?: HTMLElement
  stopReader?: () => void
  effects: Animation[]
  done?: () => void
}

function findBlade(branch: string) {
  return document.querySelector<SVGGElement>(`.history-tree .tree-leaf[data-branch="${branch}"] .branch-blade`)
}

export function leavesDetailForWorkspace(from: RouteLocationNormalizedLoaded, to: RouteLocationNormalizedLoaded) {
  return !!from.params.jobId && from.name !== 'preview'
    && (to.path === '/jobs/new' || to.name === 'settings' || to.name === 'account')
}

// 树叶在 SVG 中从 (0, 0) 延伸至 (600, 0)。沿用悬停时的缩放和倾角，以叶脉中点起飞。
function leafFrames(matrix: DOMMatrix, bounds: DOMRect, origin: Origin) {
  const { a, b, c, d, e, f } = matrix
  const x = e + 300 * a - bounds.left
  const y = f + 300 * b
  const angle = Math.atan2(b, a) * 180 / Math.PI
  const centerX = bounds.width / 2
  const centerY = bounds.height / 2
  const size = Math.hypot(bounds.width, bounds.height) / 600
  // 叶尖可朝任意一端，取转动角度较小的方向铺开。
  const turn = Math.round((angle + 25) / 180) * 180 - 25
  function pose(x: number, y: number, degrees: number, sx: number, sy: number) {
    return `translate(${x}px,${y}px) rotate(${degrees}deg) scale(${sx},${sy})`
  }
  return [
    { offset: 0, transform: pose(x, y, angle, Math.hypot(a, b), Math.hypot(c, d)),
      color: origin.color, fill: origin.fill, filter: 'blur(0)', opacity: 1, easing: 'ease-in' },
    { offset: .24, transform: pose(x * .7 + centerX * .3, y * .4 + centerY * .38, angle * .45 + turn * .55 - 16,
      size * .13, size * .11), filter: 'blur(0)', easing: 'ease-out' },
    { offset: .46, transform: pose(centerX, centerY * .92, turn + 9, size * .36, size * .42),
      color: 'var(--leaf-light)', fill: 'var(--leaf-dark)', filter: 'blur(1px)', opacity: 1, easing: 'ease-in' },
    { offset: .72, transform: pose(centerX, centerY, turn, size * 1.8, size * 2.55),
      filter: 'blur(9px)', opacity: .95, easing: 'ease-out' },
    { offset: 1, transform: pose(centerX, centerY, turn, size * 2.65, size * 3.2),
      color: 'var(--leaf-light)', fill: 'var(--leaf-dark)', filter: 'blur(14px)', opacity: 0 },
  ]
}

export function useJobLeafTransition(page: Ref<HTMLElement | undefined>) {
  const router = useRouter()
  const scene = ref<InstanceType<typeof JobLeafScene>>()
  const waitingForLeaf = ref(false)
  provide(returningToUpload, waitingForLeaf)
  let origin: Origin | undefined
  let flight: Flight | undefined
  provide(shelfPosition, () => flight?.reverse ? origin?.position : undefined)

  function rememberCreated(jobId: string, branch: number) {
    origin = { jobId, branch: String(branch), color: 'var(--leaf-light)', fill: 'var(--leaf-dark)' }
  }

  // Vue 仍在路由切换时卸载旧组件并停止轮询，只短暂保留不可交互的离场画面。
  function leavePage(element: Element, done: () => void) {
    if (!flight || !(element instanceof HTMLElement)) return done()
    const run = flight
    const bounds = element.getBoundingClientRect()
    element.inert = true
    Object.assign(element.style, {
      position: 'fixed', top: bounds.top + 'px', left: bounds.left + 'px',
      width: bounds.width + 'px', margin: '0', zIndex: '2',
    })
    run.done = done
    if (run.switchingReader) {
      run.leaving = element
      return
    }
    const fade = element.animate([{ opacity: 1 }, { opacity: 0 }], {
      duration: run.reverse ? 235 : 490, easing: 'ease-in', fill: 'forwards',
    })
    run.effects.push(fade)
    fade.onfinish = () => {
      run.done?.()
      run.done = undefined
    }
  }

  watch(router.currentRoute, (to, from, cleanup) => {
    if (to.path === from.path) return
    const leavingDetail = leavesDetailForWorkspace(from, to)
    const reverse = (to.path === '/jobs' && !!from.params.jobId) || leavingDetail
    const opening = from.path === '/jobs' && !!to.params.jobId
    const switchingReader = !!to.params.jobId && to.params.jobId === from.params.jobId
      && (to.name === 'preview') !== (from.name === 'preview')
    if (!opening && !reverse && !switchingReader) {
      if (!to.params.jobId || to.params.jobId !== origin?.jobId) origin = undefined
      return
    }
    if (opening) origin = undefined
    const { frame, blade, stage } = scene.value ?? {}
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')
    if (!frame || !blade || !stage || !blade.animate || reduced?.matches
      || !window.matchMedia?.('(min-width: 721px)').matches) return

    // 进入时先记录原树的位置。返回时按当前窗口重新量取同一根枝条，兼容预览期间调整窗口大小。
    let tree: SVGSVGElement | undefined
    let matrix: DOMMatrix | null | undefined
    if (opening) {
      const jobId = String(to.params.jobId)
      const rows = Array.from(page.value?.querySelectorAll<HTMLElement>('.library-entry') ?? [])
      const row = rows.find(item => item.dataset.jobId === jobId)
      const branch = row?.dataset.branch
      if (!branch) return
      const source = findBlade(branch)
      matrix = source?.getScreenCTM?.()
      if (!source?.ownerSVGElement || !matrix) return
      const { color, fill } = getComputedStyle(source)
      const position = row && window.scrollY > 0
        ? { jobId, top: row.getBoundingClientRect().top, rows: rows.indexOf(row) + 1 } : undefined
      origin = { jobId, branch, color, fill, position }
      // 树通过 Teleport 挂在正文外。只保留这棵装饰树，去掉已起飞的叶片。
      tree = source.ownerSVGElement.cloneNode(true) as SVGSVGElement
      tree.style.animation = 'none'
      tree.querySelector(`.tree-leaf[data-branch="${branch}"] .branch-blade`)?.remove()
      document.body.append(tree)
    } else if (reverse && origin?.jobId !== from.params.jobId) return

    const start = origin
    const run: Flight = { reverse, switchingReader, effects: [] }
    flight = run
    // 先让原任务的叶片归枝，再由另一根枝条展开上传框里的空叶。
    waitingForLeaf.value = leavingDetail && to.path === '/jobs/new'
    const { innerWidth, innerHeight } = window
    function resized() {
      if (window.innerWidth !== innerWidth || window.innerHeight !== innerHeight) finish()
    }
    const finish = () => {
      if (flight !== run) return
      flight = undefined
      waitingForLeaf.value = false
      run.stopReader?.()
      run.done?.()
      run.done = undefined
      for (const effect of run.effects) effect.cancel()
      run.effects.length = 0
      tree?.remove()
      tree = undefined
      stage.hidden = true
      frame.style.removeProperty('left')
      window.removeEventListener('resize', resized)
      reduced?.removeEventListener?.('change', finish)
    }
    cleanup(() => {
      // 刚打开任务就切走时，取消尚未展开的画面，避免从全屏重新起飞。
      if (flight === run && opening) origin = undefined
      finish()
    })
    window.addEventListener('resize', resized)
    reduced?.addEventListener?.('change', finish)
    nextTick(() => {
      if (flight !== run) return
      const content = page.value
      if (!content) return finish()
      if (switchingReader) {
        if (!run.leaving) return finish()
        run.stopReader = expandReader(run.leaving, content, frame, finish)
        return
      }
      if (!start) return finish()
      const target = reverse ? findBlade(start.branch) : undefined
      const pose = matrix ?? target?.getScreenCTM?.()
      if (!pose) return finish()
      const full = (reverse ? from : to).name === 'preview'
      frame.style.left = stage.style.left = full ? '0px' : 'var(--rail-width)'
      stage.hidden = false
      const timing: KeyframeAnimationOptions = {
        duration: reverse ? 900 : 1120, direction: reverse ? 'reverse' : 'normal', fill: 'both',
      }
      function play(el: Element, frames: Keyframe[]) {
        const animation = el.animate(frames, timing)
        run.effects.push(animation)
        return animation
      }
      const motion = play(blade, leafFrames(pose, stage.getBoundingClientRect(), start))
      play(stage, [
        { offset: 0, opacity: 1, backgroundColor: 'transparent' },
        { offset: .46, backgroundColor: 'transparent' },
        { offset: .71, opacity: 1, backgroundColor: 'var(--wash)' },
        { offset: 1, opacity: 0, backgroundColor: 'var(--paper)' },
      ])
      play(frame, [{ offset: 0, opacity: 0 }, { offset: .64, opacity: 0 }, { offset: 1, opacity: 1 }])
      for (const edge of frame.children) {
        play(edge, [{ offset: .6, scale: '2.2', easing: 'ease-out' }, { offset: 1, scale: '1' }])
      }
      const hidden = { opacity: 0, visibility: 'hidden' }
      const shown = { opacity: 1, visibility: 'visible' }
      const shelf = [shown, { offset: .12, ...shown }, { offset: .55, ...hidden }, hidden]
      const reading = [hidden, { offset: .68, ...hidden }, shown]
      play(full ? content.closest('.workspace') ?? content : content, reverse ? shelf : reading)
      if (tree) play(tree, shelf)
      if (target?.ownerSVGElement) {
        play(target.ownerSVGElement, shelf)
        play(target, [{ opacity: 1 }, { offset: .07, opacity: 0 }, { opacity: 0 }])
      }
      motion.finished.then(finish, finish)
    })
  })

  return { scene, leavePage, rememberCreated, flying: () => !!flight }
}
