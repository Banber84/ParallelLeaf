// @contributor QiHao
import { onScopeDispose, ref, shallowRef } from 'vue'
import { useSession } from './useSession'

export function useJobTrash(onRemovedElsewhere?: (jobId: string) => void) {
  // 工作区切换账号时会重新挂载。这里只保存任务编号，书名和状态始终取自服务端。
  const userId = useSession().user.value?.userId
  const key = 'parallelleaf.trash.' + userId
  const ids = shallowRef(new Set<string>())
  const storageError = ref(false)

  function read() {
    if (!userId) return new Set<string>()
    const raw = localStorage.getItem(key)
    if (!raw) return new Set<string>()
    try {
      const value: unknown = JSON.parse(raw)
      if (Array.isArray(value)) return new Set<string>(value.filter(id => typeof id === 'string' && id))
    } catch { /* 无效记录不应隐藏书架上的任务。 */ }
    return new Set<string>()
  }

  function sync() {
    try {
      ids.value = read()
      storageError.value = false
    } catch {
      storageError.value = true
    }
  }

  function save(next: Set<string>) {
    if (!userId) return false
    try {
      if (next.size) localStorage.setItem(key, JSON.stringify([...next]))
      else localStorage.removeItem(key)
      ids.value = next
      storageError.value = false
      return true
    } catch {
      storageError.value = true
      return false
    }
  }

  function isTrashed(jobId: string) {
    // 永久删除确认期间，其他标签页可能已经恢复了该任务。
    sync()
    return !storageError.value && ids.value.has(jobId)
  }

  function setTrashed(jobId: string, trashed: boolean) {
    // 写入前合并其他标签页刚刚保存的变化。写入失败时保留原行。
    sync()
    if (storageError.value) return false
    const next = new Set(ids.value)
    if (trashed) next.add(jobId)
    else next.delete(jobId)
    return save(next)
  }

  function forget(missing: string[]) {
    if (!missing.length) return
    sync()
    const next = new Set(ids.value)
    for (const id of missing) next.delete(id)
    // 服务端已确认任务不存在，即使无法清理本地存储也不再展示。
    if (storageError.value || !save(next)) ids.value = next
  }

  function onStorage(event: StorageEvent) {
    if (event.key !== key && event.key !== null) return
    const previous = ids.value
    sync()
    // 其他标签页可能执行了恢复或永久删除，列表需核对该任务是否仍然存在。
    if (onRemovedElsewhere && event.key === key) {
      for (const id of previous) if (!ids.value.has(id)) onRemovedElsewhere(id)
    }
  }
  sync()
  window.addEventListener('storage', onStorage)
  onScopeDispose(() => window.removeEventListener('storage', onStorage))

  return { ids, storageError, setTrashed, isTrashed, forget }
}
