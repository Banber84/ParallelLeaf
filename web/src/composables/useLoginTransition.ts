// @contributor QiHao
import { nextTick, ref } from 'vue'

function ease(t: number, from: number, to: number) {
  const x = Math.min(1, Math.max(0, (t - from) / (to - from)))
  return x * x * (3 - 2 * x)
}

// 让工作区的标志从书封背后起飞，最后一帧恢复它自身的尺寸、位置和配色。
function flyLeaf(leaf: SVGSVGElement, start: DOMRect) {
  const end = leaf.getBoundingClientRect()
  if (!end.width || !end.height) return
  const dx = start.left + start.width / 2 - end.left - end.width / 2
  const dy = start.top + start.height / 2 - end.top - end.height / 2
  // 先向右上方飘起，再回旋落下。预先采样轨迹，由浏览器在关键帧之间插值。
  const frames = Array.from({ length: 61 }, (_, index) => {
    const t = index / 60
    const pulse = (a: number, peak: number, b: number) => ease(t, a, peak) * (1 - ease(t, peak, b))
    const x = dx * (1 - ease(t, .31, .82) + .14 * pulse(.06, .38, .6))
    const y = dy * (1 - ease(t, .04, .93) - .17 * pulse(.04, .34, .55) + .21 * pulse(.4, .58, .8))
    const size = 1 - ease(t, .035, .92)
    const sx = 1 + (start.width / end.width - 1) * size
    const sy = 1 + (start.height / end.height - 1) * size
    // 沿着叶脉收拢、展开，保持两片色块之间的留白。
    const turn = pulse(.14, .405, .65)
    const dip = pulse(.55, .7, .88)
    const angle = -8 * pulse(0, .13, .26) + 40 * turn - 17 * dip + 6 * pulse(.8, .91, 1)
    const fold = 1 - .62 * turn - .24 * dip
    return {
      transform: `translate(${x}px, ${y}px) rotate(${angle}deg) scale(${sx}, ${sy}) rotate(-35deg) scaleY(${fold}) rotate(35deg)`,
    }
  })
  leaf.animate(frames, 1500)
  const green = { color: 'var(--leaf-light)', fill: 'var(--leaf-dark)' }
  leaf.animate([green, {}], { delay: 815, duration: 475, fill: 'backwards' })
}

export function useLoginTransition() {
  const workspace = ref<HTMLElement>()

  function leaveLogin(page: Element, done: () => void) {
    const source = page.querySelector('.login-page .still-life .leaf-mark')
    if (!source || !(page instanceof HTMLElement) || !page.animate) return done()
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return done()
    const start = source.getBoundingClientRect()
    if (!start.width || !start.height || start.bottom <= 0 || start.top >= window.innerHeight) return done()

    // 旧页暂时脱离文档流，工作区可以立即挂载并开始请求数据。
    page.style.top = page.getBoundingClientRect().top + 'px'
    page.setAttribute('inert', '')
    page.animate([{ opacity: 1 }, { opacity: 0, transform: 'translateY(14px)' }], {
      duration: 300, easing: 'ease-in', fill: 'forwards',
    }).finished.then(done, done)
    nextTick(() => {
      const target = workspace.value
      const leaf = target?.querySelector<SVGSVGElement>('.brand-link .leaf-mark')
      if (!target || !leaf) return
      flyLeaf(leaf, start)
      const reveal = { duration: 460, delay: 360, easing: 'ease-out', fill: 'backwards' } as const
      target.querySelector('.rail')?.animate([{ backgroundColor: 'transparent' }, {}], reveal)
      target.querySelector('.brand-link')?.animate([{ borderColor: 'transparent' }, {}], { ...reveal, delay: 1050 })
      const show = (selector: string, delay: number) => {
        target.querySelector(selector)?.animate([
          { opacity: 0, transform: 'translateY(10px)', visibility: 'hidden' },
          { opacity: 1, transform: 'none', visibility: 'visible' },
        ], { ...reveal, delay })
      }
      show('.content', 750)
      show('.account', 820)
      show('nav', 1090)
      show('.brand span', 1120)
    })
  }

  return { workspace, leaveLogin }
}
