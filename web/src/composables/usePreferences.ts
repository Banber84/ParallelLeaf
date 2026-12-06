// @contributor QiHao
import { ref, watch } from 'vue'

export type Theme = 'light' | 'dark'
export type Locale = 'zh-CN' | 'en'

function readPreference(key: string) {
  try { return localStorage.getItem('parallelleaf.' + key) }
  catch { return null }
}

export const theme = ref<Theme>(readPreference('theme') === 'dark' ? 'dark' : 'light')
export const locale = ref<Locale>(readPreference('locale') === 'en' ? 'en' : 'zh-CN')

export function applyPreferences() {
  watch(theme, value => { document.documentElement.dataset.theme = value }, { immediate: true, flush: 'sync' })
  watch(locale, value => { document.documentElement.lang = value }, { immediate: true, flush: 'sync' })
  for (const [key, preference] of Object.entries({ theme, locale })) {
    watch(preference, value => {
      try { localStorage.setItem('parallelleaf.' + key, value) }
      catch { /* 浏览器禁用存储时，本次会话仍可切换。 */ }
    }, { flush: 'sync' })
  }
}
