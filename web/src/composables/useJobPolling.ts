// @contributor QiHao
import { onMounted, onScopeDispose, ref } from 'vue'
import { detail, type Job } from '../api/jobs'
import { ApiError, errorText } from '../api/client'

export function useJobPolling(id: string) {
  const job = ref<Job>()
  const error = ref('')
  const missing = ref(false)
  let timer: ReturnType<typeof setTimeout> | undefined
  let request: AbortController | undefined

  function stop() {
    clearTimeout(timer)
    request?.abort()
  }
  async function refresh() {
    stop()
    error.value = ''
    const controller = new AbortController()
    request = controller
    try {
      const next = await detail(id, controller.signal)
      if (controller.signal.aborted) return
      missing.value = false
      job.value = next
      if (next.status === 'pending' || next.status === 'running') timer = setTimeout(refresh, 2000)
    } catch (e) {
      if (controller.signal.aborted) return
      if (e instanceof ApiError && e.status === 404) {
        missing.value = true
        job.value = undefined
      } else error.value = errorText(e)
    }
  }
  onMounted(refresh)
  onScopeDispose(stop)
  return { job, error, missing, refresh }
}
