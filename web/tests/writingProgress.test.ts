// @contributor QiHao
import { enableAutoUnmount, mount } from '@vue/test-utils'
import { afterEach, expect, it, vi } from 'vitest'
import type { Job } from '../src/api/jobs'
import BranchProgress from '../src/components/BranchProgress.vue'

const job: Job = {
  jobId: 'book', title: 'Harbor', createdAt: '2026-12-01T00:00:00Z', sourceLang: 'en', targetLang: 'zh',
  status: 'running', stage: 'translating', completed: 1, total: 4, formats: [], error: null,
}
function progress(changes: Partial<Job> = {}) {
  return mount(BranchProgress, { props: { job: { ...job, ...changes }, paused: false } })
}
enableAutoUnmount(afterEach)
afterEach(() => vi.unstubAllGlobals())

it('解析时叶片留白，得到段数后笔尖随已译比例移动', async () => {
  const wrapper = progress({ stage: 'parsing', completed: 0, total: null })
  const ink = () => Number(wrapper.get('svg.writing-leaf path.ink').attributes('stroke-dashoffset'))
  const pen = () => wrapper.get('g.pen').attributes('transform')?.split('rotate')[0]
  expect(wrapper.get('[role=progressbar]').attributes('aria-valuenow')).toBeUndefined()
  expect(ink()).toBe(1)
  await wrapper.setProps({ job })
  expect(ink()).toBe(.75)
  const first = pen()
  await wrapper.setProps({ job: { ...job, completed: 3 } })
  expect(ink()).toBe(.25)
  expect(pen()).not.toBe(first)
})

it('写满叶片后仍在导出，任务成功才出现完成标记', async () => {
  const wrapper = progress({ stage: 'exporting', completed: 4 })
  expect(wrapper.get('path.ink').attributes('stroke-dashoffset')).toBe('0')
  expect(wrapper.find('g.pen').exists()).toBe(true)
  expect(wrapper.find('.check').exists()).toBe(false)
  await wrapper.setProps({ job: { ...job, completed: 4, status: 'succeeded', stage: null, formats: ['epub', 'pdf'] } })
  expect(wrapper.find('g.pen').exists()).toBe(false)
  expect(wrapper.find('.check').exists()).toBe(true)
})

it('新任务首次查询就已完成，等空叶落定后才开始书写，最后才显示勾号', async () => {
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  const frames = vi.fn<typeof requestAnimationFrame>().mockReturnValue(1)
  vi.stubGlobal('requestAnimationFrame', frames)
  vi.stubGlobal('cancelAnimationFrame', vi.fn())
  const wrapper = mount(BranchProgress, { props: {
    job: { ...job, status: 'succeeded', completed: 4 }, paused: false, starting: true,
  } })
  const ink = () => Number(wrapper.get('path.ink').attributes('stroke-dashoffset'))
  expect(wrapper.get('[role=progressbar]').attributes('aria-valuenow')).toBe('4')
  expect(ink()).toBe(1)
  expect(frames).not.toHaveBeenCalled()
  await wrapper.setProps({ starting: false })
  frames.mock.calls[0][0](performance.now() + 400)
  await wrapper.vm.$nextTick()
  expect(ink()).toBeGreaterThan(0)
  expect(ink()).toBeLessThan(1)
  expect(wrapper.find('.check').exists()).toBe(false)
  frames.mock.calls[1][0](performance.now() + 1500)
  await wrapper.vm.$nextTick()
  expect(ink()).toBe(0)
  expect(wrapper.find('.check').exists()).toBe(true)
})

it('暂停或失败时停止书写，保留上次确认的笔迹', async () => {
  const wrapper = progress()
  expect(wrapper.find('.active').exists()).toBe(true)
  await wrapper.setProps({ paused: true })
  expect(wrapper.find('.active').exists()).toBe(false)
  expect(wrapper.get('path.ink').attributes('stroke-dashoffset')).toBe('0.75')
  await wrapper.setProps({ paused: false, job: { ...job, status: 'failed' } })
  expect(wrapper.find('.active, .check').exists()).toBe(false)
  expect(wrapper.get('path.ink').attributes('stroke-dashoffset')).toBe('0.75')
})

it('减少动态效果时直接显示新笔迹，不请求过渡帧', async () => {
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(prefers-reduced-motion: reduce)' }))
  const frame = vi.fn()
  vi.stubGlobal('requestAnimationFrame', frame)
  const wrapper = progress()
  await wrapper.setProps({ job: { ...job, completed: 2 } })
  expect(wrapper.get('path.ink').attributes('stroke-dashoffset')).toBe('0.5')
  expect(frame).not.toHaveBeenCalled()
})
