// @contributor QiHao
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { mount, flushPromises, type VueWrapper } from '@vue/test-utils'
import { defineComponent } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import UploadView from '../src/views/UploadView.vue'
import HistoryView from '../src/views/HistoryView.vue'
import DetailView from '../src/views/DetailView.vue'
import BilingualPreview from '../src/components/BilingualPreview.vue'
import FilePicker from '../src/components/FilePicker.vue'
import HistoryTree from '../src/components/HistoryTree.vue'
import { useSession } from '../src/composables/useSession'
import { useShelfTree } from '../src/composables/useShelfTree'

const http = vi.fn<typeof fetch>()
const wrappers: VueWrapper[] = []
const response = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
const okUpload = (id: string) => response({ upload_id: id, expires_at: new Date(Date.now() + 60000).toISOString() })
const row = {
  job_id: 'job-a', display_title: 'Harbor', source_lang: 'en', target_lang: 'zh', created_at: '2026-12-01T00:00:00Z',
  completed_paragraphs: 3, total_paragraphs: 9, stage: 'translating', error: null, download_formats: [],
}
beforeEach(() => { localStorage.clear(); http.mockReset(); vi.stubGlobal('fetch', http) })
afterEach(() => {
  for (const wrapper of wrappers.splice(0)) wrapper.unmount()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})
async function setup(page: typeof UploadView | typeof DetailView, path: string) {
  const router = createRouter({ history: createMemoryHistory(), routes: [
    { path: '/jobs', component: { template: '<div />' } },
    { path: '/jobs/new', component: UploadView },
    { path: '/jobs/:jobId', component: DetailView, props: true },
    { path: '/jobs/:jobId/preview', component: { template: '<div />' } },
  ] })
  await router.push(path)
  const global = { plugins: [router] }
  const wrapper = page === UploadView ? mount(UploadView, { global }) : mount(DetailView, { props: { jobId: 'job-a' }, global })
  wrappers.push(wrapper)
  return { wrapper, router }
}

describe('文件预检与创建', () => {
  it('选择第二个文件后，即使前一个请求迟到也只提交当前上传', async () => {
    let finishFirst!: (response: Response) => void
    http.mockImplementationOnce(() => new Promise(resolve => { finishFirst = resolve }))
      .mockResolvedValueOnce(okUpload('B')).mockResolvedValueOnce(response({ job_id: 'job-a' }, 202))
    const { wrapper, router } = await setup(UploadView, '/jobs/new')
    const picker = wrapper.getComponent(FilePicker)
    picker.vm.$emit('select', new File(['a'], 'a.txt'))
    picker.vm.$emit('select', new File(['b'], 'b.txt'))
    await flushPromises()
    finishFirst(okUpload('A'))
    await flushPromises()
    expect(http.mock.calls[0][1]?.signal?.aborted).toBe(true)
    await wrapper.get('form').trigger('submit')
    await flushPromises()
    expect(JSON.parse(String(http.mock.calls[2][1]?.body)).upload_id).toBe('B')
    expect(router.currentRoute.value.path).toBe('/jobs/job-a')
  })

  it('预检失败后在选文件区显示原因并禁止创建', async () => {
    http.mockResolvedValue(response({ error: { code: 'TXT_INVALID_ENCODING', message: '请使用 UTF-8' } }, 422))
    const { wrapper } = await setup(UploadView, '/jobs/new')
    wrapper.getComponent(FilePicker).vm.$emit('select', new File(['a'], 'bad.txt'))
    await flushPromises()
    expect(wrapper.get('[role=alert]').text()).toContain('请使用 UTF-8')
    expect(wrapper.get('form .primary').attributes('disabled')).toBeDefined()
  })

  it('取消选择会中止预检，迟到的结果不能恢复文件或启用创建按钮', async () => {
    let finish!: (response: Response) => void
    http.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    const { wrapper } = await setup(UploadView, '/jobs/new')
    wrapper.getComponent(FilePicker).vm.$emit('select', new File(['Hello'], 'hello.txt'))
    await flushPromises()
    expect(wrapper.get('.drop-zone .chosen-file').text()).toBe('hello.txt')
    await wrapper.get('.file-actions .text-button').trigger('click')
    expect(http.mock.calls[0][1]?.signal?.aborted).toBe(true)
    finish(okUpload('cancelled'))
    await flushPromises()
    expect(wrapper.find('.chosen-file').exists()).toBe(false)
    expect(wrapper.get('.drop-zone').text()).toContain('拖入或粘贴')
    expect(wrapper.get('form .primary').attributes('disabled')).toBeDefined()
    await wrapper.get('form').trigger('submit')
    expect(http).toHaveBeenCalledTimes(1)
  })
})

describe('详情状态与轮询', () => {
  it.each([null, 0])('解析时总段数为 %s，保留阶段且不显示百分比', async total => {
    http.mockResolvedValueOnce(response({ ...row, status: 'running', stage: 'parsing',
      completed_paragraphs: 0, total_paragraphs: total }))
    const { wrapper } = await setup(DetailView, '/jobs/job-a')
    await flushPromises()
    expect(wrapper.text()).toContain('正在解析原书')
    expect(wrapper.text()).not.toContain('%')
  })

  it('笔迹按轮询结果更新，段落翻译达到 100% 后仍须等待两种成品生成', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const translated = { ...row, completed_paragraphs: 9, stage: 'exporting' }
    http.mockResolvedValueOnce(response({ ...row, status: 'running' }))
      .mockResolvedValueOnce(response({ ...translated, status: 'running' }))
      .mockResolvedValueOnce(response({ ...translated, status: 'succeeded', download_formats: ['epub', 'pdf'] }))
      .mockResolvedValueOnce(response({ chapters: [{ chapter_order: 1, title: 'First Light' }],
        chapter_order: 1, page: 1, page_size: 50, total_paragraphs: 1,
        paragraphs: [{ paragraph_order: 1, source_text: 'Sea', target_text: '海' }] }))
    const { wrapper } = await setup(DetailView, '/jobs/job-a')
    await flushPromises()
    expect(wrapper.find('progress').exists()).toBe(false)
    expect(wrapper.find('.branch-progress svg').exists()).toBe(true)
    expect(wrapper.get('[role=progressbar]').attributes()).toMatchObject({ 'aria-valuenow': '3', 'aria-valuemax': '9' })
    expect(wrapper.text()).toContain('33%')

    await vi.advanceTimersByTimeAsync(2000)
    expect(wrapper.text()).toContain('正在生成 EPUB 和 PDF')
    expect(wrapper.text()).toContain('已翻译 9 / 9 段')
    expect(wrapper.text()).toContain('100%')
    expect(wrapper.get('[role=progressbar]').attributes('aria-valuenow')).toBe('9')
    expect(wrapper.find('.downloads, .reader').exists()).toBe(false)

    await vi.advanceTimersByTimeAsync(2000)
    expect(wrapper.text()).toContain('下载 EPUB')
    expect(wrapper.text()).toContain('下载 PDF')
    expect(wrapper.get('.reader a').attributes('href')).toBe('/jobs/job-a/preview')
    expect(wrapper.get('.reader .pair').text()).toContain('海')
  })

  it('完成一次查询后再轮询，离开时取消在途请求和定时器', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    http.mockResolvedValueOnce(response({ ...row, status: 'running' }))
      .mockImplementationOnce(() => new Promise(() => {}))
    const { wrapper } = await setup(DetailView, '/jobs/job-a')
    await flushPromises()
    expect(wrapper.text()).toContain('已翻译 3 / 9 段')
    await vi.advanceTimersByTimeAsync(8000)
    expect(http).toHaveBeenCalledTimes(2)
    wrappers.pop()?.unmount()
    expect(http.mock.calls[1][1]?.signal?.aborted).toBe(true)
    await vi.advanceTimersByTimeAsync(4000)
    expect(http).toHaveBeenCalledTimes(2)
  })

  it('失败停止轮询，重试同一任务后恢复排队状态', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    http.mockResolvedValueOnce(response({ ...row, status: 'failed',
      error: { message: '翻译超时', retryable: true, code: 'TRANSLATION_TIMEOUT' } }))
      .mockResolvedValueOnce(response({ job_id: 'job-a', status: 'pending' }, 202))
      .mockResolvedValueOnce(response({ ...row, status: 'pending' }))
    const { wrapper } = await setup(DetailView, '/jobs/job-a')
    await flushPromises()
    await vi.advanceTimersByTimeAsync(4000)
    expect(http).toHaveBeenCalledTimes(1)
    expect(wrapper.text()).toContain('已翻译 3 / 9 段')
    expect(wrapper.text()).toContain('33%')
    await wrapper.get('button.primary').trigger('click')
    await flushPromises()
    expect(http.mock.calls[1][0]).toBe('/api/v1/jobs/job-a/retry')
    expect(wrapper.text()).toContain('已重新排队')
    expect(wrapper.text()).not.toContain('下载 EPUB')
  })
})

it('预览按章分页，原译文按文本显示，翻页后聚焦章节标题', async () => {
  const data = { chapters: [{ chapter_order: 1, title: 'First Light' }], chapter_order: 1,
    page: 1, page_size: 50, total_paragraphs: 51,
    paragraphs: [{ paragraph_order: 1, source_text: '<i>Harbor</i>', target_text: '港口' }] }
  const second = { ...data, page: 2, paragraphs: [{ ...data.paragraphs[0], paragraph_order: 51 }] }
  http.mockResolvedValueOnce(response(data)).mockResolvedValueOnce(response(second))
  const parent = defineComponent({ components: { BilingualPreview }, template: '<BilingualPreview job-id="job-a" />' })
  const wrapper = mount(parent, { attachTo: document.body })
  wrappers.push(wrapper)
  await flushPromises()
  expect(wrapper.get('.pair p').text()).toBe('<i>Harbor</i>')
  expect(wrapper.find('.pair i').exists()).toBe(false)
  await wrapper.get('.pagination button:last-child').trigger('click')
  await flushPromises()
  expect(String(http.mock.calls[1][0])).toContain('page=2')
  expect(document.activeElement).toBe(wrapper.get('h3').element)
  await wrapper.findAll('input')[0]!.setValue(false)
  wrappers.pop()?.unmount()
  http.mockResolvedValueOnce(response(second))
  const reopened = mount(parent)
  wrappers.push(reopened)
  await flushPromises()
  expect(String(http.mock.calls[2][0])).toContain('chapter_order=1&page=2')
  expect(reopened.find('p[lang="en"]').exists()).toBe(false)
  expect(reopened.get('p[lang="zh-CN"]').text()).toBe('港口')
})

it('长目录可展开，单语阅读跨章保留，章末与书末操作互斥', async () => {
  const chapters = Array.from({ length: 12 }, (_, i) => ({ chapter_order: i + 1, title: 'Chapter ' + (i + 1) }))
  http.mockImplementation(async url => {
    const query = new URL(String(url), 'https://example.test').searchParams
    const order = Number(query.get('chapter_order'))
    return response({ chapters, chapter_order: order, page: Number(query.get('page')), page_size: 50,
      total_paragraphs: order === 1 ? 51 : 1,
      paragraphs: [{ paragraph_order: 1, source_text: 'Sea', target_text: '海' }] })
  })
  const wrapper = mount(BilingualPreview, { props: { jobId: 'job-a' } })
  wrappers.push(wrapper)
  await flushPromises()
  expect(wrapper.find('.chapter-ending').exists()).toBe(false)
  await wrapper.get('[aria-label="展开全部章节"]').trigger('click')
  expect(wrapper.findAll('.reader-chapters button').filter(b => b.text().startsWith('Chapter'))).toHaveLength(12)
  const [english, chinese] = wrapper.findAll('input')
  await english!.setValue(false)
  expect(chinese!.element.disabled).toBe(true)
  await wrapper.findAll('.reader-chapters button').find(b => b.text() === 'Chapter 11')!.trigger('click')
  await flushPromises()
  await wrapper.get('.chapter-ending button').trigger('click')
  await flushPromises()
  expect(wrapper.get('h3').text()).toBe('Chapter 12')
  expect(wrapper.find('p[lang="en"]').exists()).toBe(false)
  expect(wrapper.get('.chapter-ending').text()).toBe('本书完')
  expect(wrapper.find('.chapter-ending button').exists()).toBe(false)
})

describe('跨设备阅读进度', () => {
  const { user } = useSession()
  const progressPath = '/api/v1/jobs/job-a/reading-progress'
  const key = 'parallelleaf.reader.["reader-a","job-a"]'
  const page = {
    chapter_order: 2, page: 2, page_size: 50, total_paragraphs: 52,
    chapters: [{ chapter_order: 2, title: 'Harbor' }],
    paragraphs: [51, 52].map(n => ({ paragraph_order: n, source_text: 'Sea', target_text: '海' })),
  }
  beforeEach(() => { user.value = { userId: 'reader-a', username: 'Reader', nickname: '', bio: '' } })
  afterEach(() => { user.value = null })

  async function openReader() {
    const wrapper = mount(BilingualPreview, { props: { jobId: 'job-a' } })
    wrappers.push(wrapper)
    await flushPromises()
    return wrapper
  }

  it('使用服务端章段和语言恢复，旧页面写入冲突后不再覆盖', async () => {
    localStorage.setItem(key, JSON.stringify({ chapter: 1, page: 1, language: 'en' }))
    http.mockResolvedValueOnce(response({ chapter_order: 2, paragraph_order: 52, language: 'zh', version: 4 }))
      .mockResolvedValueOnce(response(page))
      .mockResolvedValueOnce(response({ error: { code: 'READING_PROGRESS_CONFLICT' } }, 409))
    const wrapper = await openReader()
    expect(http.mock.calls[0][0]).toBe(progressPath)
    expect(http.mock.calls[1][0]).toContain('chapter_order=2&page=2')
    expect(http).toHaveBeenCalledTimes(2)
    expect(wrapper.find('p[lang="en"]').exists()).toBe(false)
    await wrapper.findAll('input')[0].setValue(true)
    await flushPromises()
    expect(http.mock.calls[2][1]?.method).toBe('PUT')
    expect(JSON.parse(String(http.mock.calls[2][1]?.body))).toEqual({
      chapter_order: 2, paragraph_order: 52, language: 'both', version: 4,
    })
    expect(wrapper.get('.reader-sync').text()).toContain('其他设备')
    await wrapper.findAll('input')[0].setValue(false)
    expect(http).toHaveBeenCalledTimes(3)
  })

  it('滚动停止后保存页内位置，连续滚动只发出一次保存请求', async () => {
    vi.useFakeTimers()
    http.mockResolvedValueOnce(response({ chapter_order: 2, paragraph_order: 51, language: 'both', version: 2 }))
      .mockResolvedValueOnce(response(page))
      .mockResolvedValueOnce(response({ version: 3 }))
    const wrapper = await openReader()
    const [first, second] = wrapper.findAll('.pair')
    vi.spyOn(first.element, 'getBoundingClientRect').mockReturnValue({ top: -200, bottom: -20 } as DOMRect)
    vi.spyOn(second.element, 'getBoundingClientRect').mockReturnValue({ top: -20, bottom: 500 } as DOMRect)
    window.dispatchEvent(new Event('scroll'))
    await vi.advanceTimersByTimeAsync(300)
    window.dispatchEvent(new Event('scroll'))
    await vi.advanceTimersByTimeAsync(300)
    expect(http).toHaveBeenCalledTimes(2)
    await vi.advanceTimersByTimeAsync(100)
    expect(http).toHaveBeenCalledTimes(3)
    expect(JSON.parse(String(http.mock.calls[2][1]?.body))).toEqual({
      chapter_order: 2, paragraph_order: 52, language: 'both', version: 2,
    })
  })

  it('从吸顶栏切换语言时保留当前段落的位置，并同步新的语言模式', async () => {
    const scrollBy = vi.fn()
    vi.stubGlobal('scrollBy', scrollBy)
    vi.stubGlobal('innerHeight', 320)
    http.mockResolvedValueOnce(response({ chapter_order: 2, paragraph_order: 51, language: 'both', version: 2 }))
      .mockResolvedValueOnce(response(page))
      .mockResolvedValueOnce(response({ version: 3 }))
    const wrapper = await openReader()
    Object.defineProperty(wrapper.get('.reader-tools').element, 'offsetHeight', { value: 110 })
    const [first, second] = wrapper.findAll('.pair')
    vi.spyOn(first.element, 'getBoundingClientRect').mockReturnValue({ top: -80, bottom: 100 } as DOMRect)
    vi.spyOn(second.element, 'getBoundingClientRect').mockImplementation(() => {
      const top = second.find('[lang="en"]').exists() ? 100 : 30
      return { top, bottom: top + 180, height: 180 } as DOMRect
    })
    await wrapper.get('.reader-languages input').setValue(false)
    await flushPromises()
    expect(scrollBy).toHaveBeenCalledWith(0, -70)
    expect(JSON.parse(String(http.mock.calls[2][1]?.body))).toEqual({
      chapter_order: 2, paragraph_order: 52, language: 'zh', version: 2,
    })
  })

  it('进度接口暂不可用时回退到本机记录，正文仍可阅读', async () => {
    localStorage.setItem(key, JSON.stringify({ chapter: 2, paragraph: 52, language: 'en' }))
    http.mockRejectedValueOnce(new Error('模拟读取失败')).mockResolvedValueOnce(response(page))
      .mockRejectedValueOnce(new Error('模拟保存失败'))
    const wrapper = await openReader()
    expect(http.mock.calls[1][0]).toContain('chapter_order=2&page=2')
    expect(wrapper.get('.reader-sync').text()).toContain('暂未同步')
    expect(wrapper.find('p[lang="zh-CN"]').exists()).toBe(false)
    expect(wrapper.get('p[lang="en"]').text()).toBe('Sea')
  })

  it('首次同步旧浏览器页码，快速切换语言时按版本串行写入', async () => {
    localStorage.setItem(key, JSON.stringify({ chapter: 2, page: 2, language: 'en' }))
    let saved!: (value: Response) => void
    http.mockResolvedValueOnce(response(null)).mockResolvedValueOnce(response(page))
      .mockImplementationOnce(() => new Promise(resolve => { saved = resolve }))
      .mockResolvedValueOnce(response({ version: 2 }))
    const wrapper = await openReader()
    expect(JSON.parse(String(http.mock.calls[2][1]?.body))).toEqual({
      chapter_order: 2, paragraph_order: 51, language: 'en', version: 0,
    })
    await wrapper.findAll('input')[1].setValue(true)
    await wrapper.findAll('input')[0].setValue(false)
    expect(http).toHaveBeenCalledTimes(3)
    saved(response({ version: 1 }))
    await flushPromises()
    expect(JSON.parse(String(http.mock.calls[3][1]?.body))).toEqual({
      chapter_order: 2, paragraph_order: 51, language: 'zh', version: 1,
    })
  })
})

describe('翻译历史', () => {
  const { user } = useSession()
  const account = { userId: 'user-a', username: 'Reader', nickname: '', bio: '' }
  beforeEach(() => { user.value = { ...account } })
  afterEach(() => { user.value = null })

  const books = [
    { ...row, status: 'succeeded' },
    { ...row, job_id: 'job-b', display_title: 'Other', status: 'succeeded' },
  ]
  async function openHistory(items = books, total?: number, cursor: string | null = null) {
    http.mockResolvedValueOnce(response({ items, total, next_cursor: cursor }))
    const wrapper = mount(HistoryView, {
      attachTo: document.body,
      global: { stubs: { RouterLink: { props: ['to'], template: '<a href="#"><slot /></a>' } } },
    })
    wrappers.push(wrapper)
    await flushPromises()
    return wrapper
  }

  function openBackground() {
    let state!: ReturnType<typeof useShelfTree>
    const page = defineComponent({
      components: { HistoryTree },
      setup() { state = useShelfTree(); return state },
      template: '<HistoryTree :branches="branches" :colored="colored" :trashed="trashed" />',
    })
    wrappers.push(mount(page))
    return state
  }

  function expectLeaves(colored: number, { falling = 0, ground = 0, returning = 0, fading = 0 } = {}) {
    const tree = document.querySelector('.history-tree')
    expect(tree).not.toBeNull()
    expect(tree!.querySelectorAll('.tree-leaf.colored')).toHaveLength(colored)
    for (const [state, count] of Object.entries({ falling, ground, returning, fading })) {
      expect(tree!.querySelectorAll('.' + state + '-leaf'), state).toHaveLength(count)
    }
  }

  async function finishLeaf(state: 'falling' | 'returning' | 'fading', event = 'animationend') {
    document.querySelector('.history-tree .' + state + '-leaf')!.dispatchEvent(new Event(event))
    await flushPromises()
  }

  it('空历史没有着色叶片，离开页面后移除背景树', async () => {
    const wrapper = await openHistory([], 0)
    expect(wrapper.find('.empty-state').exists()).toBe(true)
    expectLeaves(0)
    wrappers.pop()?.unmount()
    expect(document.querySelector('.history-tree')).toBeNull()
  })

  it('离开书架后复用原树，修改昵称保留枝条和落叶，辅助页面不轮询', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const wrapper = await openHistory([books[0], { ...books[1], status: 'running' }], 2)
    const branch = wrapper.get('[data-job-id="job-b"]').attributes('data-branch')
    await wrapper.get('.delete-job').trigger('click')
    wrappers.pop()?.unmount()
    const tree = openBackground()
    await tree.ensureLoaded()
    user.value = { ...account, nickname: 'New name' }
    await tree.ensureLoaded()
    await vi.advanceTimersByTimeAsync(6000)
    expect(http).toHaveBeenCalledTimes(1)
    expectLeaves(1, { ground: 1 })
    expect(document.querySelector('.tree-leaf.colored')?.getAttribute('data-branch')).toBe(branch)
    const next = tree.nextBranch.value
    expect(tree.colored.value.has(next)).toBe(false)
    expect(tree.markCreated('created')).toBe(next)
    expect(tree.markCreated('created')).toBe(next)
    await flushPromises()
    expectLeaves(2, { ground: 1 })
    wrappers.pop()?.unmount()
    const reopened = await openHistory([{ ...row, status: 'pending', job_id: 'created' }, ...books], 3)
    expect(reopened.get('[data-job-id="created"]').attributes('data-branch')).toBe(String(next))
    expect(reopened.get('[data-job-id="job-b"]').attributes('data-branch')).toBe(branch)
  })

  it('直达新建页只补查一次首页，迟到的历史结果保留刚创建的任务及其位置', async () => {
    let finish!: (value: Response) => void
    http.mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve }))
    const tree = openBackground()
    const first = tree.ensureLoaded()
    const second = tree.ensureLoaded()
    const initial = tree.nextBranch.value
    expect(tree.markCreated('created')).toBe(initial)
    finish(response({ items: books, total: 21, next_cursor: 'more' }))
    await Promise.all([first, second])
    expect(tree.branches.value.get('created')).toBe(initial)
    expectLeaves(22)
    expect(tree.colored.value.has(tree.nextBranch.value)).toBe(false)
    expect(http).toHaveBeenCalledTimes(1)
  })

  it('退出后清空背景树，前一账号迟到的历史响应不能覆盖新账号', async () => {
    localStorage.setItem('parallelleaf.trash.user-a', JSON.stringify(['job-a']))
    let finish!: (value: Response) => void
    http.mockImplementationOnce(() => new Promise<Response>(resolve => { finish = resolve }))
    const pending = openBackground().ensureLoaded()
    wrappers.pop()?.unmount()
    user.value = null
    expect(http.mock.calls[0][1]?.signal?.aborted).toBe(true)
    await openBackground().ensureLoaded()
    expectLeaves(0)
    expect(http).toHaveBeenCalledTimes(1)
    wrappers.pop()?.unmount()
    user.value = { ...account, userId: 'user-b' }
    http.mockResolvedValueOnce(response({ items: [books[1]], total: 1, next_cursor: null }))
    const current = openBackground()
    await current.ensureLoaded()
    finish(response({ items: books, total: 2, next_cursor: null }))
    await pending
    expectLeaves(1)
    expect([...current.branches.value.keys()]).toEqual(['job-b'])
  })

  it('书架整行详情链接、阅读预览和移入按钮各自可聚焦，操作互不触发', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [
      { path: '/jobs/:jobId?/:action?', component: HistoryView },
    ] })
    await router.push('/jobs')
    http.mockResolvedValueOnce(response({ items: books, total: 2, next_cursor: null }))
    const wrapper = mount(HistoryView, { global: { plugins: [router] } })
    wrappers.push(wrapper)
    await flushPromises()
    const entry = wrapper.get('[data-job-id="job-b"]')
    expect(entry.findAll<HTMLElement>('a, button').map(control => control.element.tabIndex)).toEqual([0, 0, 0])
    expect(entry.find('a a, a button').exists()).toBe(false)
    expect(entry.get('a.book-row').attributes('href')).toBe('/jobs/job-b')
    await entry.get('.row-arrow').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/jobs/job-b')
    await router.push('/jobs')
    await entry.get('.preview-link').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/jobs/job-b/preview')
    await router.push('/jobs')
    await entry.get('.delete-job').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/jobs')
    await wrapper.get('.show-trash').trigger('click')
    const trashed = wrapper.get('[data-job-id="job-b"]')
    expect(trashed.find('a, .row-arrow').exists()).toBe(false)
    expect(trashed.findAll('button').map(button => button.classes()[0])).toEqual(['restore-job', 'purge-job'])
  })

  it('桌面整行悬停与键盘聚焦点亮对应叶片，移动到行内操作时保留高亮', async () => {
    const wrapper = await openHistory()
    const highlighted = () => document.querySelectorAll('.tree-leaf.highlighted')
    for (const entry of wrapper.findAll('.library-entry')) {
      const branch = entry.attributes('data-branch')
      const leaf = document.querySelector(`.tree-leaf.colored[data-branch="${branch}"]`)
      expect(leaf?.querySelector('g.branch-blade')).toBeTruthy()
      await entry.trigger('mouseenter')
      expect(highlighted()[0]).toBe(leaf)
      await entry.get('.book-row').trigger('mouseleave', { relatedTarget: entry.get('.preview-link').element })
      expect(highlighted()[0]).toBe(leaf)
      await entry.trigger('mouseleave')
      expect(highlighted()).toHaveLength(0)
      for (const selector of ['.book-row', '.preview-link', '.delete-job']) {
        const target = entry.get<HTMLElement>(selector)
        await target.trigger('mouseenter')
        expect(highlighted()).toHaveLength(1)
        expect(highlighted()[0]).toBe(leaf)
        await target.trigger('mouseleave')
        expect(highlighted()).toHaveLength(0)
        target.element.focus()
        await flushPromises()
        expect(highlighted()).toHaveLength(1)
        expect(highlighted()[0]).toBe(leaf)
        target.element.blur()
        await flushPromises()
        expect(highlighted()).toHaveLength(0)
      }
    }
    expect(localStorage.length).toBe(0)
  })

  it('窄屏触碰书架上的操作不触发树冠高亮', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: false }))
    const wrapper = await openHistory()
    await wrapper.get('.book-row').trigger('mouseenter')
    expect(document.querySelector('.tree-leaf.highlighted')).toBeNull()
  })

  it('按账号总数着色，加载下一页不重复增加叶片', async () => {
    const items = Array.from({ length: 20 }, (_, i) => ({ ...books[0], job_id: 'page-' + i }))
    const wrapper = await openHistory(items, 22, 'next')
    const firstPage = wrapper.findAll('.library-entry').map(entry => entry.attributes('data-branch'))
    expectLeaves(22)
    http.mockResolvedValueOnce(response({ items: books, total: 22, next_cursor: null }))
    await wrapper.get('.more').trigger('click')
    await flushPromises()
    const all = wrapper.findAll('.library-entry').map(entry => entry.attributes('data-branch'))
    expect(all.slice(0, 20)).toEqual(firstPage)
    expect(new Set(all).size).toBe(22)
    expectLeaves(22)
  })

  it('返回书架时新增的任务不占用原任务的叶片，后续页的位置保留到加载时', async () => {
    const wrapper = await openHistory(books, 2)
    const first = wrapper.get('[data-job-id="job-a"]').attributes('data-branch')
    const second = wrapper.get('[data-job-id="job-b"]').attributes('data-branch')
    expect(first).not.toBe(second)
    wrappers.pop()?.unmount()
    const reopened = await openHistory([{ ...books[0], job_id: 'new' }, books[0]], 3, 'next')
    expect(reopened.get('[data-job-id="job-a"]').attributes('data-branch')).toBe(first)
    expect(document.querySelector(`.tree-leaf.colored[data-branch="${second}"]`)).not.toBeNull()
    http.mockResolvedValueOnce(response({ items: [books[1]], total: 3, next_cursor: null }))
    await reopened.get('.more').trigger('click')
    await flushPromises()
    expect(reopened.get('[data-job-id="job-b"]').attributes('data-branch')).toBe(second)
    expectLeaves(3)
  })

  it('首页任务全部移入回收站后自动加载下一页，着色只计书架任务', async () => {
    const wrapper = await openHistory([books[0]], 2, 'next')
    http.mockResolvedValueOnce(response({ items: [books[1]], total: 2, next_cursor: null }))
    await wrapper.get('.delete-job').trigger('click')
    await flushPromises()
    expect(http.mock.calls.map(([url]) => url)).toEqual(['/api/v1/jobs?limit=20', '/api/v1/jobs?limit=20&cursor=next'])
    expect(wrapper.get('.row-title').text()).toContain('Other')
    expectLeaves(1, { falling: 1 })
  })

  it('轮询和永久删除同时确认任务消失时，同一片落叶只淡出一次', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    vi.stubGlobal('confirm', () => true)
    const wrapper = await openHistory([{ ...books[0], status: 'running' }, books[1]], 2)
    let finishPoll!: (value: Response) => void
    let finishDelete!: (value: Response) => void
    http.mockImplementationOnce(() => new Promise<Response>(resolve => { finishPoll = resolve }))
      .mockImplementationOnce(() => new Promise<Response>(resolve => { finishDelete = resolve }))
    await vi.advanceTimersByTimeAsync(2000)
    await wrapper.get('.delete-job').trigger('click')
    expectLeaves(1, { falling: 1 })
    await wrapper.get('.show-trash').trigger('click')
    await wrapper.get('.purge-job').trigger('click')
    expectLeaves(1, { falling: 1 })
    finishPoll(response({ error: { code: 'JOB_NOT_FOUND', message: '任务不存在。' } }, 404))
    await flushPromises()
    finishDelete(new Response(null, { status: 204 }))
    await flushPromises()
    expect(wrapper.find('.library-entry').exists()).toBe(false)
    expectLeaves(1, { fading: 1 })
    await finishLeaf('fading')
    expectLeaves(1)
  })

  it('树冠满色后连续移入回收站，落叶互不打断', async () => {
    const items = Array.from({ length: 20 }, (_, i) => ({ ...books[0], job_id: 'page-' + i }))
    const wrapper = await openHistory(items, 50, 'next')
    expectLeaves(48)
    for (const falling of [1, 2]) {
      await wrapper.get('.delete-job').trigger('click')
      await flushPromises()
      expectLeaves(48, { falling })
    }
  })

  it('恢复先移入的任务时，后一片叶子继续飘落并留在地上', async () => {
    const wrapper = await openHistory(books, 2)
    const branchA = wrapper.get('[data-job-id="job-a"]').attributes('data-branch')
    const branchB = wrapper.get('[data-job-id="job-b"]').attributes('data-branch')
    const move = wrapper.get('.delete-job')
    await move.trigger('mouseenter')
    await move.trigger('click')
    expect(document.querySelector('.tree-leaf.highlighted')).toBeNull()
    expect(document.querySelector('.falling-leaf')?.getAttribute('data-branch')).toBe(branchA)
    expect(document.querySelector('.tree-leaf.colored')?.getAttribute('data-branch')).toBe(branchB)
    expect(wrapper.get('.library-entry').attributes('data-branch')).toBe(branchB)
    await finishLeaf('falling')
    await wrapper.get('.delete-job').trigger('click')
    expectLeaves(0, { ground: 1, falling: 1 })
    await wrapper.get('.show-trash').trigger('click')
    const first = wrapper.findAll('.library-entry').find(entry => entry.text().includes('Harbor'))!
    await first.get('.restore-job').trigger('click')
    expect(wrapper.get('.row-title').text()).toContain('Other')
    expectLeaves(1, { returning: 1, falling: 1 })
    expect(document.querySelector('.returning-leaf')?.getAttribute('data-branch')).toBe(branchA)
    expect(document.querySelector('.falling-leaf')?.getAttribute('data-branch')).toBe(branchB)
    await finishLeaf('falling')
    expectLeaves(1, { returning: 1, ground: 1 })
    await finishLeaf('returning', 'animationcancel')
    await wrapper.get('.show-library').trigger('click')
    expectLeaves(1, { ground: 1 })
    expect(wrapper.get('.library-entry').attributes('data-branch')).toBe(branchA)
    expect(document.querySelector('.tree-leaf.colored')?.getAttribute('data-branch')).toBe(branchA)
    const groundPosition = () => document.querySelector<SVGGElement>('.ground-leaf')!.style.getPropertyValue('--to')
    const position = groundPosition()
    wrappers.pop()?.unmount()
    await openHistory(books, 2)
    expectLeaves(1, { ground: 1 })
    expect(groundPosition()).toBe(position)
  })

  it('减少动态效果时移入、撤销和永久删除直接更新树冠和地面', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }))
    vi.stubGlobal('confirm', () => true)
    const wrapper = await openHistory([books[0]], 1)
    expectLeaves(1)
    await wrapper.get('.delete-job').trigger('click')
    expect(wrapper.find('.empty-state').exists()).toBe(true)
    expectLeaves(0, { ground: 1 })
    await wrapper.get('.trash-undo button').trigger('click')
    expectLeaves(1)
    await wrapper.get('.delete-job').trigger('click')
    await wrapper.get('.show-trash').trigger('click')
    expectLeaves(0, { ground: 1 })
    http.mockResolvedValueOnce(new Response(null, { status: 204 }))
    await wrapper.get('.purge-job').trigger('click')
    await flushPromises()
    expectLeaves(0)
  })

  it('移入回收站无需确认，旧版接口按已加载的书架任务数着色，恢复后重新点亮', async () => {
    const confirm = vi.fn(() => false)
    vi.stubGlobal('confirm', confirm)
    const wrapper = await openHistory()
    await wrapper.get('.delete-job').trigger('click')
    expect(confirm).not.toHaveBeenCalled()
    expect(wrapper.findAll('.library-entry')).toHaveLength(1)
    expect(wrapper.get('.row-title').text()).toContain('Other')
    expectLeaves(1, { falling: 1 })
    await finishLeaf('falling')
    expectLeaves(1, { ground: 1 })
    await wrapper.get('.show-trash').trigger('click')
    expectLeaves(1, { ground: 1 })
    expect(wrapper.findAll('.library-entry')).toHaveLength(1)
    expect(wrapper.get('.library-entry').text()).toContain('Harbor')
    await wrapper.get('.restore-job').trigger('click')
    expect(wrapper.find('.library-entry').exists()).toBe(false)
    expectLeaves(2, { returning: 1 })
    await wrapper.get('.show-library').trigger('click')
    await finishLeaf('returning')
    expectLeaves(2)
    expect(wrapper.findAll('.library-entry')).toHaveLength(2)
    expect(confirm).not.toHaveBeenCalled()
    expect(http).toHaveBeenCalledTimes(1)
  })

  it('刷新后保留本地回收站，切换账号时相同的任务编号互不影响', async () => {
    const wrapper = await openHistory(books, 2)
    await wrapper.get('.delete-job').trigger('click')
    wrappers.pop()?.unmount()
    user.value = { ...account, userId: 'user-b', username: 'reader' }
    const other = await openHistory(books, 2)
    expect(other.findAll('.library-entry')).toHaveLength(2)
    await other.get('.show-trash').trigger('click')
    expect(other.find('.library-entry').exists()).toBe(false)
    expectLeaves(2)
    wrappers.pop()?.unmount()
    user.value = account
    const reopened = await openHistory(books, 2)
    expect(reopened.findAll('.library-entry')).toHaveLength(1)
    expect(reopened.get('.row-title').text()).toContain('Other')
    expectLeaves(1, { ground: 1 })
    await reopened.get('.show-trash').trigger('click')
    expect(reopened.get('.library-entry').text()).toContain('Harbor')
    expectLeaves(1, { ground: 1 })
  })

  it('取消永久删除后任务留在回收站，只发送列表查询', async () => {
    const confirm = vi.fn(() => false)
    vi.stubGlobal('confirm', confirm)
    const wrapper = await openHistory(books, 2)
    await wrapper.get('.delete-job').trigger('click')
    await finishLeaf('falling')
    await wrapper.get('.show-trash').trigger('click')
    await wrapper.get('.purge-job').trigger('click')
    expect(confirm).toHaveBeenCalledTimes(1)
    expect(http).toHaveBeenCalledTimes(1)
    expect(wrapper.get('.library-entry').text()).toContain('Harbor')
    expectLeaves(1, { ground: 1 })
  })

  it('浏览器拒绝写入时任务留在书架上，不调用删除接口', async () => {
    const wrapper = await openHistory(books, 2)
    const denied = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new Error('quota') })
    try {
      await wrapper.get('.delete-job').trigger('click')
      expect(wrapper.get('[role=alert]').text()).toContain('无法读写回收站')
      expect(wrapper.findAll('.library-entry')).toHaveLength(2)
      expectLeaves(2)
      expect(http).toHaveBeenCalledTimes(1)
    } finally { denied.mockRestore() }
  })

  it('落叶途中可撤销，再次移入后永久删除前核对其他标签页的恢复操作', async () => {
    const wrapper = await openHistory(books, 2)
    await wrapper.get('.delete-job').trigger('click')
    expect(JSON.parse(localStorage.getItem('parallelleaf.trash.user-a')!)).toEqual(['job-a'])
    expectLeaves(1, { falling: 1 })
    await wrapper.get('.trash-undo button').trigger('click')
    expectLeaves(2, { returning: 1 })
    expect(wrapper.findAll('.library-entry')).toHaveLength(2)
    await wrapper.get('.delete-job').trigger('click')
    expectLeaves(1, { falling: 1 })
    await wrapper.get('.show-trash').trigger('click')
    vi.stubGlobal('confirm', () => {
      localStorage.removeItem('parallelleaf.trash.user-a')
      return true
    })
    await wrapper.get('.purge-job').trigger('click')
    await wrapper.get('.show-library').trigger('click')
    expect(wrapper.findAll('.library-entry')).toHaveLength(2)
    expect(http).toHaveBeenCalledTimes(1)
  })

  it('刷新后从后续页找回回收站任务，只在末页清理失效编号', async () => {
    localStorage.setItem('parallelleaf.trash.user-a', JSON.stringify(['job-b', 'gone']))
    const wrapper = await openHistory([books[0]], 2, 'next')
    expect(document.querySelectorAll('.history-tree .tree-leaf.colored')).toHaveLength(1)
    http.mockResolvedValueOnce(response({ items: [books[1]], total: 2, next_cursor: null }))
    await wrapper.get('.show-trash').trigger('click')
    await flushPromises()
    expect(wrapper.get('.row-title').text()).toContain('Other')
    expect(JSON.parse(localStorage.getItem('parallelleaf.trash.user-a')!)).toEqual(['job-b'])
    expect(document.querySelectorAll('.history-tree .tree-leaf.colored')).toHaveLength(1)
    expect(document.querySelectorAll('.history-tree .ground-leaf')).toHaveLength(1)
  })

  it.each([
    { status: 204, event: 'animationend' },
    { status: 404, event: 'animationcancel' },
  ])('永久删除失败后保留地面叶片，重试收到 $status 后叶片淡出', async ({ status, event }) => {
    vi.stubGlobal('confirm', vi.fn(() => true))
    const wrapper = await openHistory(books, 2)
    await wrapper.get('.delete-job').trigger('click')
    expectLeaves(1, { falling: 1 })
    await finishLeaf('falling', event)
    await wrapper.get('.show-trash').trigger('click')
    expectLeaves(1, { ground: 1 })
    http.mockResolvedValueOnce(response({ error: { code: 'SERVER_ERROR', message: '服务暂不可用' } }, 503))
    await wrapper.get('.purge-job').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.library-entry')).toHaveLength(1)
    expectLeaves(1, { ground: 1 })
    expect(wrapper.get('.library-entry [role=alert]').text()).toContain('服务暂不可用')
    http.mockResolvedValueOnce(status === 204 ? new Response(null, { status }) :
      response({ error: { code: 'JOB_NOT_FOUND', message: '任务不存在。' } }, status))
    await wrapper.get('.purge-job').trigger('click')
    await flushPromises()
    expect(http.mock.calls.slice(1).map(([url, init]) => [url, init?.method])).toEqual([
      ['/api/v1/jobs/job-a', 'DELETE'], ['/api/v1/jobs/job-a', 'DELETE'],
    ])
    expect(wrapper.find('.library-entry').exists()).toBe(false)
    expectLeaves(1, { fading: 1 })
    await wrapper.get('.show-library').trigger('click')
    expect(wrapper.findAll('.library-entry')).toHaveLength(1)
    expect(wrapper.get('.row-title').text()).toContain('Other')
    await finishLeaf('fading', event)
    expectLeaves(1)
  })

  it('活动任务完成后自动开放预览并停止查询', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const wrapper = await openHistory([{ ...row, status: 'pending' }, books[1]])
    http.mockResolvedValueOnce(response({ ...row, status: 'succeeded' }))
    expect(wrapper.findAll('.preview-link')).toHaveLength(1)
    expectLeaves(2)
    await vi.advanceTimersByTimeAsync(2000)
    expect(wrapper.findAll('.preview-link')).toHaveLength(2)
    expectLeaves(2)
    await vi.advanceTimersByTimeAsync(6000)
    expect(http.mock.calls.map(([url]) => url)).toEqual(['/api/v1/jobs?limit=20', '/api/v1/jobs/job-a'])
  })
})
