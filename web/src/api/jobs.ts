// @contributor QiHao
import { jsonPost, request } from './client'

export type Status = 'pending' | 'running' | 'failed' | 'succeeded'
export type Format = 'epub' | 'pdf'
interface SummaryDto {
  job_id: string; display_title: string; source_lang: string; target_lang: string
  created_at: string; status: Status
}
interface DetailDto extends SummaryDto {
  stage: 'parsing' | 'translating' | 'exporting' | null
  completed_paragraphs: number; total_paragraphs: number | null
  error: { code: string; message: string; retryable: boolean } | null
  download_formats: Format[]
}
interface PreviewDto {
  chapters: { chapter_order: number; title: string }[]
  chapter_order: number; page: number; page_size: number; total_paragraphs: number
  paragraphs: { paragraph_order: number; source_text: string; target_text: string | null }[]
}

function summary(row: SummaryDto) {
  return { jobId: row.job_id, title: row.display_title, status: row.status,
    sourceLang: row.source_lang, targetLang: row.target_lang, createdAt: row.created_at }
}
const jobPath = (id: string) => '/jobs/' + encodeURIComponent(id)
export const readerPageSize = 50
export interface ReaderPosition {
  chapter: number
  paragraph: number
  language: 'both' | 'en' | 'zh'
}
interface ProgressDto {
  chapter_order: number
  paragraph_order: number
  language: ReaderPosition['language']
  version: number
}

export async function readingProgress(id: string, signal: AbortSignal) {
  const result = await request(jobPath(id) + '/reading-progress', {
    signal: AbortSignal.any([signal, AbortSignal.timeout(5000)]),
  })
  const row: ProgressDto | null = await result.json()
  return row && { chapter: row.chapter_order, paragraph: row.paragraph_order,
    language: row.language, version: row.version }
}

export async function saveReadingProgress(id: string, position: ReaderPosition, version: number) {
  const result = await request(jobPath(id) + '/reading-progress', {
    ...jsonPost({ chapter_order: position.chapter, paragraph_order: position.paragraph,
      language: position.language, version }),
    method: 'PUT', keepalive: true, signal: AbortSignal.timeout(5000),
  })
  return ((await result.json()) as ProgressDto).version
}

export async function checkFile(file: File, signal: AbortSignal) {
  const form = new FormData()
  form.append('file', file)
  const response = await request('/job-uploads', { method: 'POST', body: form, signal })
  const row: { upload_id: string; expires_at: string } = await response.json()
  return { uploadId: row.upload_id, expiresAt: row.expires_at }
}

export async function createJob(uploadId: string, signal: AbortSignal) {
  const response = await request('/jobs', jsonPost({ upload_id: uploadId, source_lang: 'en', target_lang: 'zh' }, signal))
  const row: { job_id: string } = await response.json()
  return { jobId: row.job_id, reused: response.status === 200 }
}

export async function history(cursor: string | null, signal: AbortSignal) {
  const params = new URLSearchParams({ limit: '20' })
  if (cursor) params.set('cursor', cursor)
  const row: { items: SummaryDto[]; next_cursor: string | null; total?: number } =
    await (await request('/jobs?' + params, { signal })).json()
  return { items: row.items.map(summary), nextCursor: row.next_cursor, total: row.total }
}

export async function detail(id: string, signal: AbortSignal) {
  const row: DetailDto = await (await request(jobPath(id), { signal })).json()
  return { ...summary(row), stage: row.stage, completed: row.completed_paragraphs,
    total: row.total_paragraphs, error: row.error, formats: row.download_formats }
}

export async function deleteJob(id: string, signal: AbortSignal) {
  await request(jobPath(id), { method: 'DELETE', signal })
}

export async function retryJob(id: string, signal: AbortSignal) {
  await request(jobPath(id) + '/retry', { method: 'POST', signal })
}

export async function preview(id: string, chapter: number, page: number, signal: AbortSignal) {
  const params = new URLSearchParams({ chapter_order: String(chapter), page: String(page), page_size: String(readerPageSize) })
  const row: PreviewDto = await (await request(jobPath(id) + '/preview?' + params, { signal })).json()
  return {
    chapters: row.chapters.map(c => ({ order: c.chapter_order, title: c.title })),
    chapter: row.chapter_order, page: row.page, pages: Math.max(1, Math.ceil(row.total_paragraphs / row.page_size)),
    paragraphs: row.paragraphs.map(p => ({ order: p.paragraph_order, source: p.source_text, target: p.target_text })),
  }
}

export async function download(id: string, format: Format, title: string, signal: AbortSignal) {
  const response = await request(jobPath(id) + '/download?format=' + format, { signal })
  const blob = await response.blob()
  if (signal.aborted) return
  const link = document.createElement('a')
  const url = URL.createObjectURL(blob)
  link.href = url
  link.download = (title.replace(/\.(txt|epub|pdf)$/i, '') || id) + '.' + format
  document.body.append(link)
  link.click()
  link.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export type Job = Awaited<ReturnType<typeof detail>>
export type JobSummary = ReturnType<typeof summary>
