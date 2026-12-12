<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { BookOpen, ChevronLeft, ChevronRight } from '@lucide/vue'
import { preview } from '../api/jobs'
import { useSession } from '../composables/useSession'
import { ApiError, errorText } from '../api/client'

const props = defineProps<{ jobId: string }>()
const data = ref<Awaited<ReturnType<typeof preview>>>()
const storageKey = 'parallelleaf.reader.' + JSON.stringify([useSession().user.value?.userId, props.jobId])
const chapter = ref(1)
const page = ref(1)
const showEnglish = ref(true)
const showChinese = ref(true)
try {
  const saved = JSON.parse(localStorage.getItem(storageKey) ?? 'null')
  if (Number.isSafeInteger(saved?.chapter) && saved.chapter > 0 && Number.isSafeInteger(saved.page) && saved.page > 0) {
    chapter.value = saved.chapter
    page.value = saved.page
    showEnglish.value = saved.language !== 'zh'
    showChinese.value = saved.language !== 'en'
  }
} catch { /* 存储不可用或记录损坏时从第一章开始。 */ }
function remember() {
  if (!data.value) return
  const language = !showEnglish.value ? 'zh' : !showChinese.value ? 'en' : 'both'
  try {
    localStorage.setItem(storageKey, JSON.stringify({ chapter: data.value.chapter, page: data.value.page, language }))
  } catch { /* 存储受限时仍可阅读当前页面。 */ }
}
watch([showEnglish, showChinese], remember, { flush: 'sync' })
const loading = ref(false)
const error = ref('')
const heading = ref<HTMLElement>()
const expanded = ref(false)
const chapters = computed(() => data.value?.chapters ?? [])
const currentIndex = computed(() => chapters.value.findIndex(c => c.order === chapter.value))
const current = computed(() => chapters.value[currentIndex.value])
const next = computed(() => chapters.value[currentIndex.value + 1])
const chapterLinks = computed(() => {
  const links: { key: string; chapter?: (typeof chapters.value)[number] }[] = []
  chapters.value.forEach((item, index, list) => {
    if (expanded.value || list.length <= 7 || index < 2 || index >= list.length - 2 || Math.abs(index - currentIndex.value) <= 1) {
      links.push({ key: String(item.order), chapter: item })
    } else if (links[links.length - 1]?.chapter) {
      links.push({ key: 'gap-' + index })
    }
  })
  return links
})
let request: AbortController | undefined
async function load(nextChapter: number, nextPage: number, focus = true): Promise<void> {
  request?.abort()
  const controller = new AbortController()
  request = controller
  chapter.value = nextChapter
  page.value = nextPage
  loading.value = true
  error.value = ''
  try {
    const result = await preview(props.jobId, nextChapter, nextPage, controller.signal)
    if (controller.signal.aborted) return
    if (nextPage > result.pages) return load(nextChapter, result.pages, focus)
    data.value = result
    remember()
    loading.value = false
    if (focus) {
      await nextTick()
      if (!controller.signal.aborted) heading.value?.focus()
    }
  } catch (e) {
    if (controller.signal.aborted) return
    if (!data.value && nextChapter !== 1 && e instanceof ApiError && e.code === 'CHAPTER_NOT_FOUND') {
      return load(1, 1, focus)
    }
    error.value = errorText(e)
  } finally { if (!controller.signal.aborted) loading.value = false }
}
onMounted(() => load(chapter.value, page.value, false))
onScopeDispose(() => request?.abort())
</script>
<template>
  <section class="reader panel">
    <div class="reader-tools"><h2><BookOpen :size="21" />{{ t('双语预览') }}</h2>
      <div v-if="data" class="reader-languages">
        <label><input v-model="showEnglish" type="checkbox" :disabled="!showChinese">{{ t('显示英文') }}</label>
        <label><input v-model="showChinese" type="checkbox" :disabled="!showEnglish">{{ t('显示中文') }}</label>
      </div>
      <slot />
    </div>
    <nav v-if="data" class="reader-chapters" :aria-label="t('章节')">
      <template v-for="item in chapterLinks" :key="item.key">
        <button v-if="item.chapter" :aria-current="item.chapter.order === chapter ? 'page' : undefined"
          @click="load(item.chapter.order, 1)">{{ item.chapter.title }}</button>
        <button v-else :aria-label="t('展开全部章节')" :title="t('展开全部章节')" @click="expanded = true">…</button>
      </template>
      <button v-if="expanded" @click="expanded = false">{{ t('收起章节') }}</button>
    </nav>
    <p v-if="loading" role="status">{{ t('正在读取章节…') }}</p>
    <p v-else-if="error" class="error" role="alert">{{ error }} <button @click="load(chapter, page)">{{ t('重试') }}</button></p>
    <article v-else-if="data" class="reader-body">
      <h3 ref="heading" tabindex="-1">{{ current?.title }}</h3>
      <div v-for="p in data.paragraphs" :key="p.order" class="pair" :class="{ bilingual: showEnglish && showChinese }">
        <p v-if="showEnglish" lang="en">{{ p.source }}</p><p v-if="showChinese" lang="zh-CN">{{ p.target }}</p>
      </div>
      <nav v-if="data.pages > 1" class="pagination" :aria-label="t('章节分页')">
        <button :disabled="page <= 1" @click="load(chapter, page - 1)"><ChevronLeft />{{ t('上一页') }}</button>
        <span>{{ page }} / {{ data.pages }}</span>
        <button :disabled="page >= data.pages" @click="load(chapter, page + 1)">{{ t('下一页') }}<ChevronRight /></button>
      </nav>
      <div v-if="page === data.pages" class="chapter-ending">
        <button v-if="next" @click="load(next.order, 1)">{{ t('下一章') }}<ChevronRight :size="16" /></button>
        <span v-else>{{ t('本书完') }}</span>
      </div>
    </article>
  </section>
</template>
