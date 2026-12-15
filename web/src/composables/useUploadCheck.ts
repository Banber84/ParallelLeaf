// @contributor QiHao
import { onScopeDispose, ref, shallowRef } from 'vue'
import { t } from '../i18n/messages'
import { checkFile } from '../api/jobs'
import { errorText } from '../api/client'

export function useUploadCheck() {
  const file = shallowRef<File>()
  const result = ref<Awaited<ReturnType<typeof checkFile>>>()
  const checking = ref(false)
  const error = ref('')
  let current: AbortController | undefined
  let expiry: ReturnType<typeof setTimeout> | undefined

  function reset() {
    current?.abort()
    clearTimeout(expiry)
    file.value = undefined
    result.value = undefined
    checking.value = false
    error.value = ''
  }
  function invalidate() {
    reset()
    error.value = t('上传已过期，请重新检查文件。')
  }
  async function select(next: File) {
    reset()
    file.value = next
    const controller = new AbortController()
    current = controller
    checking.value = true
    try {
      const upload = await checkFile(next, controller.signal)
      if (controller.signal.aborted) return
      result.value = upload
      expiry = setTimeout(invalidate, Math.max(0, Date.parse(upload.expiresAt) - Date.now()))
    } catch (e) {
      if (!controller.signal.aborted) error.value = errorText(e)
    } finally {
      if (!controller.signal.aborted) checking.value = false
    }
  }
  onScopeDispose(reset)
  return { file, result, checking, error, select, invalidate, clear: reset }
}
