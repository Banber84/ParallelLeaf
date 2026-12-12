// @contributor QiHao
import { ref, watch } from 'vue'
import { useRouter, type RouteLocationNormalizedLoaded } from 'vue-router'

function pageDepth(route: RouteLocationNormalizedLoaded) {
  if (route.name === 'preview') return 2
  if (route.name === 'settings' && route.query.from) return 2
  if (route.params.jobId || route.name === 'account' || route.name === 'register' || route.name === 'recover') return 1
  return 0
}

export function usePageTransition() {
  const page = ref<HTMLElement>()
  const router = useRouter()

  // 只给新内容做进场动画，旧页的表单、请求和轮询随路由切换立即释放。
  watch(router.currentRoute, (to, from, cleanup) => {
    if (!from.matched.length || to.path === from.path) return
    if (from.name === 'login' && !to.meta.public && !to.meta.shared) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return

    const container = page.value
    if (!container) return
    const target = container.querySelector('.auth-spread, .guest-settings .settings-body') ?? container
    if (!target.animate) return
    const direction = Math.sign(pageDepth(to) - pageDepth(from))
    const transform = direction ? `translateX(${direction * 12}px)` : 'translateY(10px)'
    const motion = target.animate([
      { opacity: .24, transform },
      { opacity: 1, transform: 'none' },
    ], { duration: direction ? 300 : 240, easing: 'cubic-bezier(.22, .75, .25, 1)' })
    cleanup(() => motion.cancel())
  }, { flush: 'post' })

  return page
}
