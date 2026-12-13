// @contributor QiHao
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { afterEach, expect, it, vi } from 'vitest'
import AuthView from '../src/views/AuthView.vue'
import { auth } from '../src/api/auth'

afterEach(() => vi.restoreAllMocks())

async function openForm(name: 'login' | 'register' | 'recover') {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/login', name: 'login', component: AuthView },
    { path: '/forgot-password', name: 'recover', component: AuthView },
    { path: '/register', name: 'register', component: AuthView },
    { path: '/settings', name: 'settings', component: { template: '<div />' } },
    { path: '/jobs', component: { template: '<div />' } },
  ] })
  await router.push({ name })
  const wrapper = mount(AuthView, { global: { plugins: [router] } })
  if (name === 'recover') await wrapper.get('.recovery-method button:last-child').trigger('click')
  await wrapper.get('#password').setValue('Sample123')
  if (name === 'register') {
    vi.spyOn(auth, 'login').mockRejectedValue(new Error())
    await wrapper.get('#email').setValue('reader@example.com')
    await wrapper.get('#confirm-password').setValue('Sample123')
    for (const [index, answer] of ['Book', 'Place', 'Hero'].entries()) {
      await wrapper.get('#answer-' + index).setValue(answer)
    }
  }
  return wrapper
}

it.each(['a', 'reader', 'READER', 'Reader01', 'a_b', 'a-b', 'r@home', 'a!~', 'A' + '2'.repeat(63)])('接受注册用户名 %s', async username => {
  const register = vi.spyOn(auth, 'register').mockResolvedValue()
  const form = await openForm('register')
  try {
    await form.get('#username').setValue(username)
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(register).toHaveBeenCalledWith(username, 'Sample123', ['Book', 'Place', 'Hero'], expect.any(AbortSignal))
  } finally { form.unmount() }
})

it('数字或符号开头、空白、全角符号和超长的用户名在提交前提示', async () => {
  const register = vi.spyOn(auth, 'register').mockResolvedValue()
  const form = await openForm('register')
  try {
    for (const username of ['', '1abc', '_abc', 'a b', 'a！', 'é', 'A'.repeat(65)]) {
      await form.get('#username').setValue(username)
      await form.get('form').trigger('submit')
      expect(form.get('#name-error').text()).toContain('英文字母开头')
    }
    expect(register).not.toHaveBeenCalled()
  } finally { form.unmount() }
})

it('旧用户名仍可按原样提交登录', async () => {
  const login = vi.spyOn(auth, 'login').mockResolvedValue({ userId: '1', username: '9Old_Name', nickname: '', bio: '' })
  const form = await openForm('login')
  try {
    expect(form.find('#confirm-password').exists()).toBe(false)
    expect(form.get('.forgot-link').attributes('href')).toBe('/forgot-password')
    await form.get('#username').setValue('9Old_Name')
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(login).toHaveBeenCalledWith('9Old_Name', 'Sample123', expect.any(AbortSignal))
  } finally { form.unmount() }
})

it('确认密码必填，并按原样匹配当前密码后才提交注册', async () => {
  const register = vi.spyOn(auth, 'register').mockResolvedValue()
  const form = await openForm('register')
  try {
    await form.get('#username').setValue('Reader')
    const confirmation = form.get('#confirm-password')
    await confirmation.setValue('')
    await form.get('form').trigger('submit')
    expect(form.get('#confirmation-error').text()).toBe('请再次输入密码。')
    for (const value of ['sample123', 'Sample123 ']) {
      await confirmation.setValue(value)
      await form.get('form').trigger('submit')
      expect(form.get('#confirmation-error').text()).toBe('两次输入的密码不一致。')
    }
    await confirmation.setValue('Sample123')
    await form.get('#password').setValue('New123')
    await form.get('form').trigger('submit')
    expect(register).not.toHaveBeenCalled()
    await confirmation.setValue('New123')
    expect(form.find('#confirmation-error').exists()).toBe(false)
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(register).toHaveBeenCalledTimes(1)
    expect(register).toHaveBeenCalledWith('Reader', 'New123', ['Book', 'Place', 'Hero'], expect.any(AbortSignal))
  } finally { form.unmount() }
})

it('注册时缺少任一答案会阻止提交', async () => {
  const register = vi.spyOn(auth, 'register').mockResolvedValue()
  const form = await openForm('register')
  try {
    await form.get('#username').setValue('Reader')
    await form.get('#answer-2').setValue('  ')
    await form.get('form').trigger('submit')
    expect(form.find('#answer-error').exists()).toBe(true)
    expect(register).not.toHaveBeenCalled()
  } finally { form.unmount() }
})

it('找回页提交用户名、三道题答案和两次确认的新密码', async () => {
  const reset = vi.spyOn(auth, 'resetPassword').mockResolvedValue()
  const form = await openForm('recover')
  try {
    await form.get('#username').setValue('Reader')
    for (const [index, answer] of ['Book', 'Place', 'Hero'].entries()) {
      await form.get('#answer-' + index).setValue(answer)
    }
    await form.get('form').trigger('submit')
    expect(reset).not.toHaveBeenCalled()
    await form.get('#confirm-password').setValue('Sample123')
    await form.get('form').trigger('submit')
    await flushPromises()
    expect(reset).toHaveBeenCalledWith('Reader', ['Book', 'Place', 'Hero'], 'Sample123', expect.any(AbortSignal))
  } finally { form.unmount() }
})
