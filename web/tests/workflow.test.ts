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

  it('枝叶按轮询结果更新，段落翻译达到 100% 后仍须等待两种成品生成', async () => {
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
  http.mockResolvedValueOnce(response(data)).mockResolvedValueOnce(response({ ...data, page: 2 }))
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
  http.mockResolvedValueOnce(response({ ...data, page: 2 }))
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

describe('翻译历史', () => {
  async function openHistory(status = 'succeeded') {
    http.mockResolvedValueOnce(response({ items: [
      { ...row, status }, { ...row, job_id: 'job-b', display_title: 'Other', status: 'succeeded' },
    ], next_cursor: null }))
    const wrapper = mount(HistoryView, { global: { stubs: { RouterLink: { props: ['to'], template: '<a><slot /></a>' } } } })
    wrappers.push(wrapper)
    await flushPromises()
    return wrapper
  }

  it('取消确认后保留任务，只发送列表查询', async () => {
    vi.stubGlobal('confirm', vi.fn(() => false))
    const wrapper = await openHistory()
    await wrapper.get('.delete-job').trigger('click')
    expect(http).toHaveBeenCalledTimes(1)
    expect(wrapper.findAll('.library-entry')).toHaveLength(2)
  })

  it.each([204, 404])('删除失败保留原行，重试收到 %i 后只移除对应任务', async status => {
    vi.stubGlobal('confirm', vi.fn(() => true))
    const wrapper = await openHistory()
    http.mockResolvedValueOnce(response({ error: { code: 'SERVER_ERROR', message: '服务暂不可用' } }, 503))
    await wrapper.get('.delete-job').trigger('click')
    await flushPromises()
    expect(wrapper.findAll('.library-entry')).toHaveLength(2)
    expect(wrapper.get('.library-entry [role=alert]').text()).toContain('服务暂不可用')
    http.mockResolvedValueOnce(status === 204 ? new Response(null, { status }) :
      response({ error: { code: 'JOB_NOT_FOUND', message: '任务不存在。' } }, status))
    await wrapper.get('.delete-job').trigger('click')
    await flushPromises()
    expect(http.mock.calls.slice(1).map(([url, init]) => [url, init?.method])).toEqual([
      ['/api/v1/jobs/job-a', 'DELETE'], ['/api/v1/jobs/job-a', 'DELETE'],
    ])
    expect(wrapper.findAll('.library-entry')).toHaveLength(1)
    expect(wrapper.get('.row-title').text()).toContain('Other')
  })

  it('活动任务完成后自动开放预览并停止查询', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
    const wrapper = await openHistory('pending')
    http.mockResolvedValueOnce(response({ ...row, status: 'succeeded' }))
    expect(wrapper.findAll('.preview-link')).toHaveLength(1)
    await vi.advanceTimersByTimeAsync(2000)
    expect(wrapper.findAll('.preview-link')).toHaveLength(2)
    await vi.advanceTimersByTimeAsync(6000)
    expect(http.mock.calls.map(([url]) => url)).toEqual(['/api/v1/jobs?limit=20', '/api/v1/jobs/job-a'])
  })
})
