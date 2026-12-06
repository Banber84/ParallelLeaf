// @contributor QiHao
import { ref } from 'vue'
import { auth } from '../api/auth'
import { ApiError, errorText } from '../api/client'

const user = ref<Awaited<ReturnType<typeof auth.me>> | null>(null)
const restoreError = ref('')
let known = false
let restoring: Promise<void> | undefined

function restore() {
  if (known) return Promise.resolve()
  restoring ??= auth.me().then(account => {
    user.value = account
    known = true
    restoreError.value = ''
  }).catch(error => {
    if (error instanceof ApiError && error.status === 401) {
      clear()
    } else {
      restoreError.value = errorText(error)
    }
  }).finally(() => { restoring = undefined })
  return restoring
}

function clear() {
  known = true
  user.value = null
  restoreError.value = ''
}

export function useSession() {
  return { user, restoreError, restore, clear }
}
