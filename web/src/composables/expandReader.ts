// @contributor QiHao
import { nextTick } from 'vue'

// 侧栏和左上角的叶缘同步移动。右下角保持原位，阅读区沿左边向外展开。
export function expandReader(leaving: HTMLElement, page: HTMLElement, frame: HTMLElement, finish: () => void) {
  const opening = leaving.classList.contains('workspace')
  const previous = leaving.querySelector<HTMLElement>('.content > div') ?? leaving
  const detail = opening ? previous : page
  const preview = opening ? page : previous
  const rail = detail.closest('.workspace')?.querySelector<HTMLElement>('.rail')
  if (!rail) {
    finish()
    return
  }
  const width = rail.getBoundingClientRect().width
  const effects: Animation[] = []
  function play(element: Element, frames: Keyframe[], easing = 'cubic-bezier(.44,0,.16,1)') {
    const effect = element.animate(frames, {
      duration: 680, direction: opening ? 'normal' : 'reverse', easing, fill: 'both',
    })
    effects.push(effect)
    return effect
  }
  function fade(element: Element, entering = false) {
    play(element, entering
      ? [{ opacity: 0 }, { opacity: 0, offset: .37 }, { opacity: 1, offset: .7 }, { opacity: 1 }]
      : [{ opacity: 1 }, { opacity: 0, offset: .32 }, { opacity: 0 }], 'linear')
  }

  function move(selector: string) {
    const source = detail.querySelector<HTMLElement>(selector)
    const target = preview.querySelector<HTMLElement>(selector)
    if (!source || !target) return
    const from = source.getBoundingClientRect()
    const to = target.getBoundingClientRect()
    const panel = selector === '.reader'
    const shared = panel || (selector === 'h1' && from.height === to.height
      && from.height <= parseFloat(getComputedStyle(source).lineHeight) + 1)
    if (panel) moveToolbar(source, target)
    // 始终只画一份正文，避免宽度变化后两套断行的文字叠在一起。
    if (shared) play(target, [{ visibility: 'hidden' }, { visibility: 'hidden' }])
    else {
      fade(source)
      fade(target, true)
      play(target, [{ transform: `translate(${from.left - to.left}px, ${from.top - to.top}px)` }, { transform: 'none' }])
    }
    play(source, [from, to].map(rect => ({
      transform: `translate(${rect.left - from.left}px, ${rect.top - from.top}px)`,
      ...(panel && { width: rect.width + 'px', height: rect.height + 'px', overflow: 'clip' }),
    })))
  }

  function moveToolbar(source: HTMLElement, target: HTMLElement) {
    const tools = source.querySelector('.reader-tools')
    const destination = target.querySelector('.reader-tools')
    if (!tools || !destination) return
    const areas = [tools, destination].map(el => el.getBoundingClientRect())
    // 先测完所有控件，再改变布局。独立预览中，语言选项移到原按钮的位置。
    const controls = ['h2', '.reader-languages', '.primary'].map(selector => {
      const start = tools.querySelector(selector)
      const end = destination.querySelector(selector)
      if (!start) return
      const frames = [start, end].map((el, index) => {
        const rect = (el ?? start).getBoundingClientRect()
        const area = areas[el ? index : 0]
        return { position: 'absolute', left: rect.left - area.left + 'px',
          top: rect.top - area.top + 'px', width: rect.width + 'px' }
      })
      return { start, end, frames }
    })
    for (const control of controls) {
      if (!control) continue
      play(control.start, control.frames)
      if (!control.end) fade(control.start)
    }
    play(tools, areas.map(rect => ({ position: 'relative', height: rect.height + 'px' })))
  }

  // 等新页获得排版尺寸。接口较慢时按时让出原页，避免一直挡住加载和重试提示。
  page.style.visibility = 'hidden'
  if (!opening) rail.style.visibility = 'hidden'
  frame.style.left = opening ? width + 'px' : '0px'
  let waiting = true
  const reveal = () => {
    waiting = false
    observer.disconnect()
    clearTimeout(timeout)
    page.style.removeProperty('visibility')
    rail.style.removeProperty('visibility')
  }
  const start = () => {
    if (!waiting) return
    reveal()
    play(rail, [{ transform: 'none' }, { transform: 'translateX(-100%)' }])
    const boundary = play(frame, [{ left: width + 'px' }, { left: '0px' }])
    const scrolled = [detail, preview].some(view => (view.querySelector('.reader')?.getBoundingClientRect().top ?? 0) < 0)
    if (scrolled) {
      // 续读时两页断行不同，按水平方向衔接，避免将吸顶栏和正文一起拉回书名处。
      const offset = detail.getBoundingClientRect().left - preview.getBoundingClientRect().left
      fade(detail)
      fade(preview, true)
      play(detail, [{ transform: 'none' }, { transform: `translateX(${-offset}px)` }])
      play(preview, [{ transform: `translateX(${offset}px)` }, { transform: 'none' }])
    } else if (detail.querySelector('.reader-body') && preview.querySelector('.reader-body')) {
      move('.back')
      const alternate = preview.querySelector('.preview-target')
      if (alternate) fade(alternate, true)
      move('h1')
      move('.reader')
      for (const control of detail.querySelectorAll('.detail-heading > :not(h1), .downloads, .notice, .finishing')) {
        fade(control)
      }
    } else {
      fade(detail)
      fade(preview, true)
    }
    boundary.finished.then(finish, finish)
  }
  function check() {
    if (page.querySelector('.reader-body, [role="alert"]') ||
      (page.querySelector('h1') && !page.querySelector('.reader'))) {
      // 等双语预览在 nextTick 恢复段落后再测量。
      observer.disconnect()
      void nextTick(start)
    }
  }
  const observer = new MutationObserver(check)
  const timeout = window.setTimeout(start, 220)
  observer.observe(page, { childList: true, subtree: true })
  check()
  return () => {
    reveal()
    for (const effect of effects) effect.cancel()
  }
}
