// @contributor Banber84
import { onScopeDispose, ref } from 'vue'
import { ApiError } from '../api/client'
import { readerPageSize, readingProgress, saveReadingProgress, type ReaderPosition } from '../api/jobs'
import { useSession } from './useSession'

// 详情页与独立阅读页切换时，先等同一本书尚未完成的保存。
const writes = new Map<string, Promise<void>>()

function localPosition(key: string): ReaderPosition | null {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? 'null')
    const paragraph = value?.paragraph ?? (value?.page - 1) * readerPageSize + 1
    if (Number.isSafeInteger(value?.chapter) && value.chapter > 0 &&
      Number.isSafeInteger(paragraph) && paragraph > 0) {
      return { chapter: value.chapter, paragraph,
        language: ['en', 'zh'].includes(value.language) ? value.language : 'both' }
    }
  } catch { /* 浏览器禁用存储时仍能读取服务端进度。 */ }
  return null
}

export function useReadingProgress(jobId: string) {
  const { user } = useSession()
  const owner = user.value?.userId
  const key = 'parallelleaf.reader.' + JSON.stringify([owner, jobId])
  const controller = new AbortController()
  const syncIssue = ref<'offline' | 'conflict'>()
  let version = 0
  let queued: ReaderPosition | undefined
  let last = ''
  let cached = ''

  async function restore() {
    if (!owner) return localPosition(key)
    try {
      await writes.get(key)
      const remote = await readingProgress(jobId, controller.signal)
      version = remote?.version ?? 0
      if (remote) {
        const { chapter, paragraph, language } = remote
        last = JSON.stringify({ chapter, paragraph, language })
        return { chapter, paragraph, language }
      }
    } catch {
      syncIssue.value = 'offline'
    }
    const local = localPosition(key)
    // 首次打开默认位置不写入，避免两台设备只打开书就产生版本冲突。
    if (!local || (local.chapter === 1 && local.paragraph === 1 && local.language === 'both')) {
      last = JSON.stringify({ chapter: 1, paragraph: 1, language: 'both' })
    }
    return local
  }

  async function flush() {
    while (queued && user.value?.userId === owner) {
      const position = queued
      queued = undefined
      try {
        version = await saveReadingProgress(jobId, position, version)
        syncIssue.value = undefined
      } catch (e) {
        syncIssue.value = e instanceof ApiError && e.code === 'READING_PROGRESS_CONFLICT'
          ? 'conflict' : 'offline'
        queued = undefined
        last = ''
      }
    }
  }

  function remember(position: ReaderPosition) {
    const serialized = JSON.stringify(position)
    if (cached !== serialized) {
      try {
        localStorage.setItem(key, serialized)
        cached = serialized
      } catch { /* 本地保存失败不影响同步。 */ }
    }
    if (last === serialized || !owner || syncIssue.value === 'conflict') return
    last = serialized
    queued = position
    if (!writes.has(key)) {
      writes.set(key, flush().finally(() => writes.delete(key)))
    }
  }

  onScopeDispose(() => controller.abort())
  return { restore, remember, syncIssue }
}
