// @contributor QiHao
import { afterEach, expect, it, vi } from 'vitest'
import { effectScope } from 'vue'

afterEach(() => {
  localStorage.clear()
  vi.resetModules()
})

it('从本地存储恢复偏好，切换后同步页面语言、主题和持久化值', async () => {
  localStorage.setItem('parallelleaf.theme', 'dark')
  localStorage.setItem('parallelleaf.locale', 'en')
  const { applyPreferences, theme, locale } = await import('../src/composables/usePreferences')
  const { t } = await import('../src/i18n/messages')
  const scope = effectScope()
  try {
    scope.run(applyPreferences)
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(document.documentElement.lang).toBe('en')
    expect(t('已翻译 {done} / {total} 段', { done: 2, total: 3 })).toBe('Translated 2 of 3 paragraphs')
    theme.value = 'light'
    locale.value = 'zh-CN'
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(document.documentElement.lang).toBe('zh-CN')
    expect(localStorage.getItem('parallelleaf.theme')).toBe('light')
    expect(localStorage.getItem('parallelleaf.locale')).toBe('zh-CN')
  } finally { scope.stop() }
})

it('无法识别的偏好回退到浅色中文', async () => {
  localStorage.setItem('parallelleaf.theme', 'invalid')
  localStorage.setItem('parallelleaf.locale', 'invalid')
  const { theme, locale } = await import('../src/composables/usePreferences')
  expect(theme.value).toBe('light')
  expect(locale.value).toBe('zh-CN')
})
