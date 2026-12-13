// @contributor QiHao
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import AccountView from '../src/views/AccountView.vue'
import AuthView from '../src/views/AuthView.vue'
import { useSession } from '../src/composables/useSession'

const http = vi.fn<typeof fetch>()
const account = { user_id: '1', username: 'Reader', nickname: '', bio: '' }
const email = 'reader@example.com'
const password = 'Sample123'
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const status = (masked_email: string | null, enabled = true) => reply({ enabled, masked_email })
const sent = () => new Response(null, { status: 202 })
const done = () => new Response(null, { status: 204 })
const request = (index: number) => {
  const [url, init] = http.mock.calls[index]
  return [url, init?.method, JSON.parse(String(init?.body))]
}
let wrapper: VueWrapper

beforeEach(() => {
  vi.stubGlobal('fetch', http.mockReset())
  useSession().clear()
})
afterEach(() => {
  wrapper.unmount()
  useSession().clear()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

async function open(name: 'register' | 'account' | 'recover') {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { name: 'account', path: '/account', component: AccountView },
    { name: 'register', path: '/register', component: AuthView },
    { name: 'login', path: '/login', component: AuthView },
    { name: 'recover', path: '/forgot-password', component: AuthView },
    { name: 'settings', path: '/settings', component: { template: '<div />' } },
    { path: '/jobs', component: { template: '<div />' } },
  ] })
  if (name === 'account') useSession().user.value = { ...account, userId: '1' }
  await router.push({ name })
  wrapper = mount({ template: '<RouterView :key="$route.path" />' }, { global: { plugins: [router] } })
  await flushPromises()
  return router
}

async function fill(fields: Record<string, string>) {
  for (const [id, value] of Object.entries(fields)) await wrapper.get('#' + id).setValue(value)
}
async function submit(selector = 'form') {
  await wrapper.get(selector).trigger('submit')
  await flushPromises()
}
async function send(selector: string) {
  await wrapper.get(selector + ' .code-row button').trigger('click')
  await flushPromises()
}
async function registration() {
  await fill({ username: 'Reader', password, 'confirm-password': password,
    'answer-0': 'Book', 'answer-1': 'Place', 'answer-2': 'Hero' })
}

it('注册必填有效邮箱，先创建账号再登录并自动发信，验证通过后进入书房', async () => {
  const router = await open('register')
  await registration()
  for (const value of ['', 'reader', 'reader@local', 'a..b@example.com']) {
    await fill({ email: value })
    await submit()
    expect(wrapper.find('#email-error').exists()).toBe(true)
  }
  expect(http).not.toHaveBeenCalled()
  http.mockResolvedValueOnce(reply(account, 201)).mockResolvedValueOnce(reply(account))
    .mockResolvedValueOnce(sent()).mockResolvedValueOnce(done())
  await fill({ email })
  await submit()
  expect(request(0)).toEqual(['/api/v1/auth/register', 'POST', { username: 'Reader', password, answers: ['Book', 'Place', 'Hero'] }])
  expect(request(1)).toEqual(['/api/v1/auth/login', 'POST', { username: 'Reader', password }])
  expect(request(2)).toEqual(['/api/v1/auth/me/email/code', 'POST', { action: 'bind', password, email }])
  expect(router.currentRoute.value.name).toBe('register')
  expect(wrapper.get('.code-row button').attributes('disabled')).toBeDefined()
  await fill({ 'bind-code': '012345' })
  await submit()
  expect(request(3)).toEqual(['/api/v1/auth/me/email', 'PUT', { action: 'bind', password, email, code: '012345' }])
  expect(router.currentRoute.value.path).toBe('/jobs')
})

it('注册后发信失败可以改地址继续，不重复注册', async () => {
  http.mockResolvedValueOnce(reply(account, 201)).mockResolvedValueOnce(reply(account))
    .mockResolvedValueOnce(reply({ error: { code: 'EMAIL_BINDING_CONFLICT', message: '更换邮箱' } }, 409))
    .mockResolvedValueOnce(sent())
  await open('register')
  await registration()
  await fill({ email })
  await submit()
  expect(wrapper.get('[role=alert]').text()).toContain('更换邮箱')
  await fill({ 'bind-email': 'other@example.com' })
  await send('.email-form')
  expect(request(3)).toEqual(['/api/v1/auth/me/email/code', 'POST', { action: 'bind', email: 'other@example.com', password }])
})

it('换绑同时校验两组验证码，错误后保留输入，成功后刷新脱敏地址', async () => {
  vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'] })
  http.mockResolvedValueOnce(status('r***@example.com')).mockResolvedValueOnce(sent())
    .mockResolvedValueOnce(reply({ error: { code: 'EMAIL_VERIFICATION_FAILED', message: '验证码错误或已失效。' } }, 400))
    .mockResolvedValueOnce(done()).mockResolvedValueOnce(status('n***@example.com'))
  await open('account')
  expect(wrapper.find('#answer-0').exists()).toBe(false)
  const binding = { action: 'change', email: 'new@example.com', password }
  await fill({ 'change-email': binding.email, 'change-password': password })
  await send('details')
  expect(request(1)).toEqual(['/api/v1/auth/me/email/code', 'POST', binding])
  await fill({ 'change-code': '012345' })
  await submit('details form')
  expect(http).toHaveBeenCalledTimes(2)
  await fill({ 'old-code': '000000' })
  await submit('details form')
  expect(wrapper.get('[role=alert]').text()).toContain('已失效')
  await fill({ 'old-code': '000123' })
  await submit('details form')
  expect(request(3)).toEqual(['/api/v1/auth/me/email', 'PUT', { ...binding, code: '012345', old_code: '000123' }])
  expect(wrapper.get('.address').text()).toBe('n***@example.com')
  expect((wrapper.get('#change-password').element as HTMLInputElement).value).toBe('')
  const resetButton = wrapper.get('details:nth-of-type(2) .code-row button')
  expect(resetButton.attributes('disabled')).toBeDefined()
  await vi.advanceTimersByTimeAsync(60000)
  expect(resetButton.attributes('disabled')).toBeUndefined()
})

it('注册后登录失败时返回登录页，避免重复创建账号', async () => {
  const router = await open('register')
  http.mockResolvedValueOnce(reply(account, 201)).mockRejectedValueOnce(new Error())
  await registration()
  await fill({ email })
  await submit()
  expect(http).toHaveBeenCalledTimes(2)
  expect(router.currentRoute.value.name).toBe('login')
})

it('重发前修改邮件地址会清除先前验证码，限流时不能重复请求', async () => {
  http.mockResolvedValueOnce(status(null)).mockResolvedValueOnce(reply({
    error: { code: 'EMAIL_RATE_LIMITED', message: '请求过于频繁，请稍后重试。' },
  }, 429))
  await open('account')
  await fill({ 'bind-email': email, 'bind-password': password, 'bind-code': '012345' })
  await fill({ 'bind-email': 'new@example.com' })
  expect((wrapper.get('#bind-code').element as HTMLInputElement).value).toBe('')
  await send('.email-form')
  expect(wrapper.get('[role=alert]').text()).toContain('过于频繁')
  expect(wrapper.get('.code-row button').attributes('disabled')).toBeDefined()
  await send('.email-form')
  expect(http).toHaveBeenCalledTimes(2)
})

it.each(['recover', 'account'] as const)('%s 使用邮箱验证码改密并返回登录页', async name => {
  if (name === 'account') http.mockResolvedValueOnce(status('r***@example.com'))
  const router = await open(name)
  const form = name === 'account' ? 'details:nth-of-type(2) form' : '.email-form'
  http.mockResolvedValueOnce(sent()).mockResolvedValueOnce(done())
  if (name === 'account') {
    await fill({ 'reset-email': 'another@example.com' })
    await send(form)
    expect(http).toHaveBeenCalledTimes(1)
  }
  await fill({ 'reset-email': email })
  await send(form)
  expect(request(http.mock.calls.length - 1)).toEqual(['/api/v1/auth/email/reset-password/code', 'POST', { email }])
  await fill({ 'reset-code': '000123', 'new-password': password, 'confirm-password': 'different' })
  await submit(form)
  expect(wrapper.get('[role=alert]').text()).toContain('不一致')
  await fill({ 'confirm-password': password })
  await submit(form)
  expect(request(http.mock.calls.length - 1)).toEqual(['/api/v1/auth/email/reset-password', 'POST', { email, code: '000123', new_password: password }])
  expect(useSession().user.value).toBeNull()
  expect(router.currentRoute.value.name).toBe('login')
})

it('邮箱状态加载失败可重试，邮件关闭时已绑定账号不能回退到安全问题', async () => {
  http.mockRejectedValueOnce(new Error()).mockResolvedValueOnce(status('r***@example.com', false))
  await open('account')
  expect(wrapper.find('#answer-0').exists()).toBe(false)
  await wrapper.get('section:nth-of-type(2) button').trigger('click')
  await flushPromises()
  expect(wrapper.text()).toContain('邮件服务未启用')
  expect(wrapper.find('#answer-0').exists()).toBe(false)
  expect(wrapper.find('.email-form').exists()).toBe(false)
})

it('未绑定账号可以绑定邮箱，也可以用安全问题改密', async () => {
  http.mockResolvedValueOnce(status(null)).mockResolvedValueOnce(done())
  const router = await open('account')
  expect(wrapper.find('#bind-email').exists()).toBe(true)
  await fill({ 'answer-0': 'Book', 'answer-1': 'Place', 'answer-2': 'Hero', 'new-password': password, 'confirm-password': password })
  await submit('details:nth-of-type(2) form')
  expect(request(1)[0]).toBe('/api/v1/auth/me/password')
  expect(router.currentRoute.value.name).toBe('login')
})
