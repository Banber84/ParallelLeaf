// @contributor QiHao
import { provide, ref, watch, type InjectionKey, type Ref } from 'vue'
import { useRouter, type RouteLocationNormalizedLoaded } from 'vue-router'
import { leavesDetailForWorkspace, useJobLeafTransition } from './useJobLeafTransition'
import type WorkspaceBackdrop from '../components/WorkspaceBackdrop.vue'

export const writingStage: InjectionKey<Ref<InstanceType<typeof WorkspaceBackdrop> | undefined>> = Symbol('writingStage')

function pageDepth(route: RouteLocationNormalizedLoaded) {
  if (route.name === 'preview') return 2
  if (route.name === 'settings' && route.query.from) return 2
  if (route.params.jobId || route.name === 'account' || route.name === 'register' || route.name === 'recover') return 1
  return 0
}

export function usePageTransition() {
  const page = ref<HTMLElement>()
  const router = useRouter()
  const { scene, leavePage, rememberCreated, flying } = useJobLeafTransition(page)
  const backdrop = ref<InstanceType<typeof WorkspaceBackdrop>>()
  provide(writingStage, backdrop)

  // 只给新内容做进场动画，旧页的表单、请求和轮询随路由切换立即释放。
  watch(router.currentRoute, (to, from, cleanup) => {
    if (!from.matched.length || to.path === from.path || flying()) return
    if (from.name === 'login' && !to.meta.public && !to.meta.shared) return
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) return

    const container = page.value
    if (!container) return
    const target = container.querySelector('.auth-spread, .guest-settings .settings-body') ?? container
    if (!target.animate) return
    const direction = Math.sign(pageDepth(to) - pageDepth(from))
    // 空叶飞入上传框或进度卡片时需要稳定的落点，页面本身只淡入。
    const transform = to.path === '/jobs/new' || (from.path === '/jobs/new' && to.params.jobId) ? 'none'
      : direction ? `translateX(${direction * 12}px)` : 'translateY(10px)'
    const motion = target.animate([
      { opacity: .24, transform },
      { opacity: 1, transform: 'none' },
    ], { duration: direction ? 300 : 240, easing: 'cubic-bezier(.22, .75, .25, 1)' })
    // 直接打开或刷新详情没有可追溯的枝条，收起两角的叶缘，让工作区从原处显现。
    const frame = scene.value?.frame
    const fold = frame && leavesDetailForWorkspace(from, to) && window.matchMedia?.('(min-width: 721px)').matches
      ? frame.animate([{ opacity: 1 }, { opacity: 0, transform: 'scale(1.12)' }],
        { duration: 360, easing: 'ease-out' })
      : undefined
    cleanup(() => {
      motion.cancel()
      fold?.cancel()
    })
  }, { flush: 'post' })

  return { page, scene, leavePage, backdrop, rememberCreated }
}
