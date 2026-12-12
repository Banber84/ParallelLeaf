// @contributor QiHao
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, expect, it, onTestFinished, vi } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import App from '../src/App.vue'
import FilePicker from '../src/components/FilePicker.vue'
import * as jobs from '../src/api/jobs'
import { useSession } from '../src/composables/useSession'
import { router as appRouter } from '../src/router'

let wrapper: VueWrapper
const flights: { direction?: PlaybackDirection; finish: () => void; cancel: ReturnType<typeof vi.fn> }[] = []
const measured: string[] = []
const items: jobs.JobSummary[] = ['a', 'b'].map(jobId => ({
  jobId, title: jobId, status: 'succeeded', createdAt: '2026-12-01T00:00:00Z', sourceLang: 'en', targetLang: 'zh',
}))

// jsdom 不提供 SVG 坐标变换和 Web Animations。由测试控制飞行何时完成。
function mockMethod(prototype: object, name: string, value: unknown) {
  const original = Object.getOwnPropertyDescriptor(prototype, name)
  Object.defineProperty(prototype, name, { configurable: true, value })
  onTestFinished(() => {
    if (original) Object.defineProperty(prototype, name, original)
    else Reflect.deleteProperty(prototype, name)
  })
}

function measure(this: SVGElement) {
  const branch = this.closest('.tree-leaf')?.getAttribute('data-branch')
  if (!branch) {
    return { a: 1, b: 0, c: 0, d: 1, e: 0, f: 0, inverse: () => ({ multiply: (matrix: DOMMatrix) => matrix }) }
  }
  measured.push(branch)
  return { a: .1, b: 0, c: 0, d: .1, e: Number(branch) * 40, f: 300 }
}
function animate(this: Element, frames: Keyframe[], options: KeyframeAnimationOptions) {
  const cancel = vi.fn()
  const finished = new Promise<void>(finish => {
    if (this.matches('.page-leaf, .draft-art.carrying') || (this.matches('.leaf-frame') && 'left' in frames[0])) {
      flights.push({ direction: options.direction, finish, cancel })
    }
  })
  return { finished, cancel }
}

afterEach(() => {
  wrapper?.unmount()
  useSession().clear()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  flights.length = measured.length = 0
})

async function openShelf(desktop = true, reduced = false, showDetail = false) {
  mockMethod(Element.prototype, 'animate', animate)
  mockMethod(SVGElement.prototype, 'getScreenCTM', measure)
  vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(min-width: 721px)' ? desktop : reduced }))
  useSession().user.value = { userId: '1', username: 'Reader', nickname: '', bio: '' }
  vi.spyOn(jobs, 'history').mockResolvedValue({ items, total: items.length, nextCursor: null })
  const router = createRouter({ history: createMemoryHistory(), routes: appRouter.options.routes })
  await router.push('/jobs')
  wrapper = mount(App, { attachTo: document.body, global: {
    plugins: [router], stubs: { transition: false, DetailView: !showDetail, PreviewView: !showDetail },
  } })
  await flushPromises()
  return router
}

it.each([['.book-row', '/jobs/b'], ['.preview-link', '/jobs/b/preview']])(
  '从书架进入 %s 时放大所选叶片，返回时逆向飞回同一枝条', async (link, path) => {
    const router = await openShelf()
    const row = wrapper.get('[data-job-id="b"]')
    const branch = row.attributes('data-branch')
    await row.get(link).trigger('mouseenter')
    expect(document.querySelector('.tree-leaf.highlighted')?.getAttribute('data-branch')).toBe(branch)
    await row.get(link).trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe(path)
    expect(measured).toEqual([branch])
    expect(flights[0].direction).toBe('normal')
    flights[0].finish()
    await flushPromises()
    expect(document.querySelector('.history-tree')).toBeNull()
    expect(wrapper.get('.leaf-frame').classes()).toContain('open')
    expect(wrapper.get('.leaf-frame').classes().includes('full')).toBe(link === '.preview-link')

    await router.push('/jobs')
    await flushPromises()
    expect(measured).toEqual([branch, branch])
    expect(flights[1].direction).toBe('reverse')
    flights[1].finish()
    await flushPromises()
    expect(wrapper.get('.leaf-stage').attributes('hidden')).toBeDefined()
    expect(wrapper.get('.leaf-frame').classes()).not.toContain('open')
    expect(document.querySelectorAll('.history-tree')).toHaveLength(1)
  })

it('飞行中切换到设置，取消动画并只保留一棵当前账号的背景树', async () => {
  const router = await openShelf()
  await router.push('/jobs/a')
  await flushPromises()
  await router.push('/settings')
  await flushPromises()
  expect(flights[0].cancel).toHaveBeenCalledOnce()
  expect(document.querySelector('.library-entry')).toBeNull()
  expect(document.querySelectorAll('.history-tree')).toHaveLength(1)
  expect(document.querySelectorAll('.history-tree[data-background="tree"] .colored')).toHaveLength(2)
  await router.push('/account')
  await flushPromises()
  expect(document.querySelectorAll('.history-tree .tree-leaf.colored')).toHaveLength(2)
  expect(jobs.history).toHaveBeenCalledTimes(1)
  expect(wrapper.get('.leaf-stage').attributes('hidden')).toBeDefined()
})

async function openDetail() {
  const router = await openShelf(true, false, true)
  vi.spyOn(jobs, 'detail').mockResolvedValue({
    ...items[0], stage: null, total: 1, completed: 1, formats: ['epub', 'pdf'], error: null,
  })
  vi.spyOn(jobs, 'preview').mockResolvedValue({
    chapters: [{ order: 1, title: 'The Pier' }], chapter: 1, page: 1, pages: 1,
    paragraphs: [{ order: 1, source: 'The sea', target: '大海' }],
  })
  await router.push('/jobs/a')
  await flushPromises()
  flights[0].finish()
  await flushPromises()
  return router
}

it('同一任务的详情向左扩展为独立预览，收回后保留返回书架的枝条', async () => {
  await openDetail()
  await wrapper.get('.reader .primary').trigger('click')
  await flushPromises()
  expect(wrapper.get('.leaf-stage').attributes('hidden')).toBeDefined()
  expect(document.querySelector<HTMLElement>('.workspace')?.inert).toBe(true)
  expect(flights[1].direction).toBe('normal')
  flights[1].finish()
  await flushPromises()
  expect(document.querySelector('.workspace')).toBeNull()
  expect(wrapper.get('.reading-room .reader-body').text()).toContain('大海')
  await wrapper.get('.back').trigger('click')
  await flushPromises()
  expect(document.querySelector<HTMLElement>('.reading-room')?.inert).toBe(true)
  expect(flights[2].direction).toBe('reverse')
  flights[2].finish()
  await flushPromises()
  expect(document.querySelector('.reading-room')).toBeNull()
  await wrapper.get('.back').trigger('click')
  await flushPromises()
  expect(flights[3].direction).toBe('reverse')
  expect(measured).toEqual(['0', '0'])
  flights[3].finish()
  await flushPromises()
})

it('预览还在加载时切到设置，取消等待并移除原任务画面', async () => {
  const router = await openDetail()
  vi.mocked(jobs.preview).mockImplementationOnce(() => new Promise(() => {}))
  await router.push('/jobs/a/preview')
  await flushPromises()
  expect(document.querySelector<HTMLElement>('.workspace')?.inert).toBe(true)
  await router.push('/settings')
  await flushPromises()
  expect(document.querySelector('.reading-room, .reader')).toBeNull()
  expect(document.querySelectorAll('.workspace')).toHaveLength(1)
  expect(wrapper.get('.leaf-frame').element.getAttribute('style') || '').not.toContain('left:')
  expect(flights).toHaveLength(1)
})

it('新建页的钢笔进场动画不覆盖 SVG 定位，结束后释放笔身变换', async () => {
  const router = await openShelf()
  const play = vi.spyOn(Element.prototype, 'animate')
  await router.push('/jobs/new')
  await flushPromises()
  const pen = document.querySelector<SVGGElement>('.draft-art .pen')!
  const body = pen.querySelector('.pen-body')
  expect(pen.getAttribute('transform')).toContain('translate(406 168) rotate(43)')
  expect(play.mock.contexts).not.toContain(pen)
  const index = play.mock.contexts.indexOf(body!)
  expect(index).toBeGreaterThanOrEqual(0)
  expect(play.mock.calls[index][1]).toMatchObject({ fill: 'backwards' })
})

it('空叶展开后创建任务，笔尖落地才开始写，返回时飞回空叶出发的枝条', async () => {
  const router = await openShelf(true, false, true)
  const created: jobs.Job = {
    ...items[0], jobId: 'new-book', status: 'running', stage: 'translating',
    total: 4, completed: 1, formats: [], error: null,
  }
  vi.spyOn(jobs, 'checkFile').mockResolvedValue({ uploadId: 'file', expiresAt: new Date(Date.now() + 60000).toISOString() })
  vi.spyOn(jobs, 'createJob').mockResolvedValue({ jobId: created.jobId, reused: false })
  vi.spyOn(jobs, 'detail').mockResolvedValue(created)
  await router.push('/jobs/new')
  await flushPromises()
  const [branch] = measured
  expect(document.querySelector(`.tree-leaf[data-branch="${branch}"]`)?.classList.contains('colored')).toBe(false)
  expect(document.querySelector('.draft-art .pen')).not.toBeNull()
  wrapper.getComponent(FilePicker).vm.$emit('select', new File(['Hello'], 'hello.txt'))
  await flushPromises()
  await wrapper.get('.upload-panel').trigger('submit')
  await flushPromises()
  expect(document.querySelector('.draft-art.carrying')).not.toBeNull()
  expect(wrapper.get('path.ink').attributes('stroke-dashoffset')).toBe('1')
  flights[0].finish()
  await flushPromises()
  expect(document.querySelector('.draft-art')).toBeNull()
  expect(wrapper.get('path.ink').attributes('stroke-dashoffset')).toBe('0.75')
  vi.mocked(jobs.history).mockResolvedValue({ items: [created, ...items], total: 3, nextCursor: null })
  await router.push('/jobs')
  await flushPromises()
  expect(flights[1].direction).toBe('reverse')
  expect(measured.at(-1)).toBe(branch)
  expect(wrapper.get('[data-job-id="new-book"]').attributes('data-branch')).toBe(branch)
  flights[1].finish()
  await flushPromises()
})

it('从后续页进入阅读，返回时补齐原来的分页并让任务留在缩小后的窗口内', async () => {
  const router = await openShelf()
  const scrollBy = vi.fn()
  vi.stubGlobal('scrollBy', scrollBy)
  vi.stubGlobal('scrollY', 300)
  const row = wrapper.get<HTMLElement>('[data-job-id="b"]')
  vi.spyOn(row.element, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 620, 600, 90))
  await row.get('.preview-link').trigger('click')
  await flushPromises()
  flights[0].finish()
  await flushPromises()

  vi.mocked(jobs.history)
    .mockResolvedValueOnce({ items: [items[0]], total: 2, nextCursor: 'page-2' })
    .mockResolvedValueOnce({ items: [items[1]], total: 2, nextCursor: null })
  vi.stubGlobal('innerHeight', 540)
  vi.spyOn(Element.prototype, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 920, 600, 90))
  await router.push('/jobs')
  await flushPromises()
  expect(jobs.history).toHaveBeenLastCalledWith('page-2', expect.any(AbortSignal))
  expect(scrollBy).toHaveBeenCalledWith(0, 920 - (540 - 90 - 16))
  flights[1].finish()
  await flushPromises()
})

it.each([[false, false], [true, true]])('桌面模式 %s、减少动态效果 %s 时跳过叶片飞行', async (desktop, reduced) => {
  const router = await openShelf(desktop, reduced)
  await router.push('/jobs/a')
  await flushPromises()
  expect(router.currentRoute.value.path).toBe('/jobs/a')
  expect(flights).toHaveLength(0)
  expect(document.querySelector('.history-tree')).toBeNull()
})
