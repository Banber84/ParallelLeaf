// @contributor QiHao
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../src/App.vue'
import { auth } from '../src/api/auth'
import { ApiError } from '../src/api/client'
import { useSession } from '../src/composables/useSession'
import { router as appRouter } from '../src/router'

const account = { userId: '1', username: 'Reader', nickname: '', bio: '' }
const animate = vi.fn((_frames: Keyframe[]) => ({ finished: Promise.resolve(), cancel: vi.fn() }))
const originalAnimate = Object.getOwnPropertyDescriptor(Element.prototype, 'animate')
let wrapper: VueWrapper

beforeEach(() => {
  // jsdom 没有布局和 Web Animations，为书封和侧栏提供不同的实际边界。
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockImplementation(function (this: Element) {
    return this.closest('.rail') ? new DOMRect(20, 30, 40, 28) : new DOMRect(100, 140, 400, 350)
  })
  Object.defineProperty(Element.prototype, 'animate', { configurable: true, value: animate })
  vi.stubGlobal('matchMedia', () => ({ matches: false }))
  vi.spyOn(auth, 'login').mockResolvedValue(account)
})

afterEach(() => {
  wrapper?.unmount()
  useSession().clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  if (originalAnimate) Object.defineProperty(Element.prototype, 'animate', originalAnimate)
  else Reflect.deleteProperty(Element.prototype, 'animate')
})

async function openLogin(next = '/jobs') {
  const router = createRouter({ history: createMemoryHistory(), routes: appRouter.options.routes })
  await router.push({ name: 'login', query: { next } })
  wrapper = mount(App, { attachTo: document.body, global: {
    plugins: [router],
    stubs: { transition: false, HistoryView: true, DetailView: true, PreviewView: true },
  } })
  await wrapper.get('#username').setValue(account.username)
  await wrapper.get('#password').setValue('Sample123')
  return router
}

async function submit() {
  await wrapper.get('form').trigger('submit')
  await flushPromises()
}

it('登录失败不播放动画，重试成功后叶片落在工作区品牌旁，切换页面不重播', async () => {
  vi.mocked(auth.login).mockRejectedValueOnce(new ApiError(401, 'INVALID_CREDENTIALS', '账号或密码错误。'))
  const router = await openLogin()
  await submit()
  expect(wrapper.get('[role=alert]').text()).toBe('账号或密码错误。')
  expect(animate).not.toHaveBeenCalled()

  await submit()
  expect(router.currentRoute.value.path).toBe('/jobs')
  expect(wrapper.find('.guest').exists()).toBe(false)
  expect(animate.mock.contexts).toContain(wrapper.get('.brand-link .leaf-mark').element)
  const rail = wrapper.get('.rail').element
  animate.mockClear()
  await router.push('/jobs/new')
  expect(wrapper.get('.rail').element).toBe(rail)
  expect(animate.mock.contexts).toEqual([wrapper.get('.content > div').element])
  expect(animate.mock.calls[0][0][0].transform).toBe('none')
  expect(wrapper.find('.drop-zone .draft-art').exists()).toBe(true)
})

it('减少动态效果时直接打开原目标，保留品牌叶片', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  const router = await openLogin('/jobs/new')
  await submit()
  expect(router.currentRoute.value.path).toBe('/jobs/new')
  expect(wrapper.find('.drop-zone .draft-art').exists()).toBe(true)
  expect(wrapper.find('.brand-link .leaf-mark').exists()).toBe(true)
  await router.push('/jobs')
  await router.push('/jobs/harbor/preview')
  expect(animate).not.toHaveBeenCalled()
})

it('返回无侧栏的独立阅读页时跳过转场', async () => {
  const router = await openLogin('/jobs/harbor/preview')
  await submit()
  expect(router.currentRoute.value.path).toBe('/jobs/harbor/preview')
  expect(wrapper.find('.reading-room').exists()).toBe(true)
  expect(animate).not.toHaveBeenCalled()
})

it('注册、找回密码和登录前设置只切换正文，快速切换时取消上一次动画', async () => {
  const router = await openLogin()
  expect(animate).not.toHaveBeenCalled()
  await router.push('/register')
  const first = animate.mock.results[0].value
  expect(animate.mock.contexts[0]).toBe(wrapper.get('.auth-spread').element)
  await router.push('/settings?from=register')
  expect(first.cancel).toHaveBeenCalledOnce()
  expect(animate.mock.contexts[1]).toBe(wrapper.get('.settings-body').element)
  await router.push('/forgot-password')
  expect(animate).toHaveBeenCalledTimes(3)
  expect(wrapper.findAll('#reset-email')).toHaveLength(1)
  expect(wrapper.find('#username').exists()).toBe(false)
  expect(wrapper.find('.guest[inert]').exists()).toBe(false)
})

it('从列表进入详情和独立阅读页再返回时方向相反，同页更新不重播', async () => {
  const router = await openLogin()
  await submit()
  animate.mockClear()
  await router.push('/jobs/harbor')
  await router.push('/jobs/harbor/preview')
  expect(animate.mock.contexts[1]).toBe(wrapper.get('.reading-room > div').element)
  await router.push('/jobs/harbor')
  await router.push('/jobs')
  await router.replace('/jobs?tab=all')
  const starts = animate.mock.calls.map(([frames]) => frames[0].transform)
  const forward = expect.stringMatching(/^translateX\(\d/)
  const back = expect.stringMatching(/^translateX\(-/)
  expect(starts).toEqual([forward, forward, back, back])
})

it('退出账号后立即移除工作区，只播放登录表单的进场动画', async () => {
  vi.spyOn(auth, 'logout').mockResolvedValue()
  const router = await openLogin('/account')
  await submit()
  animate.mockClear()
  await wrapper.get('.account button').trigger('click')
  await flushPromises()
  expect(router.currentRoute.value.name).toBe('login')
  expect(wrapper.find('.workspace').exists()).toBe(false)
  expect(animate.mock.contexts).toEqual([wrapper.get('.auth-spread').element])
})
