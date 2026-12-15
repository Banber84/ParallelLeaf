<!-- @contributor QiHao -->
<!-- @contributor Banber84 -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { computed, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { BookOpen, ChevronLeft, ChevronRight } from '@lucide/vue'
import { preview, readerPageSize } from '../api/jobs'
import { useReadingProgress } from '../composables/useReadingProgress'
import { ApiError, errorText } from '../api/client'

const props = defineProps<{ jobId: string }>()
const data = ref<Awaited<ReturnType<typeof preview>>>()
const { restore, remember, syncIssue } = useReadingProgress(props.jobId)
const chapter = ref(1)
const page = ref(1)
const showEnglish = ref(true)
const showChinese = ref(true)
const tools = ref<HTMLElement>()
const languages = ref<HTMLElement>()
const article = ref<HTMLElement>()
let paragraph = 1
let disposed = false
let scrollTimer: ReturnType<typeof setTimeout> | undefined

function savePosition() {
  if (!data.value || loading.value || error.value) return
  const language = !showEnglish.value ? 'zh' : !showChinese.value ? 'en' : 'both'
  remember({ chapter: data.value.chapter, paragraph, language })
}
function toolbarHeight() {
  // 窄屏下工具栏使用 display: contents，只有语言选项吸顶。
  return tools.value?.offsetHeight || languages.value?.offsetHeight || 0
}
function visibleParagraph() {
  if (!article.value || loading.value) return
  // 以工具栏下第一行正文为准，忽略上一段末尾的留白。
  const anchor = toolbarHeight() + 24
  const first = Array.from(article.value.querySelectorAll<HTMLElement>('[data-paragraph]'))
    .find(el => el.getBoundingClientRect().bottom > anchor)
  if (!first || first.getBoundingClientRect().top >= window.innerHeight) return
  return first
}
function saveVisibleParagraph() {
  clearTimeout(scrollTimer)
  scrollTimer = undefined
  const first = visibleParagraph()
  if (!first) return
  paragraph = Number(first.dataset.paragraph)
  savePosition()
}
function onScroll() {
  clearTimeout(scrollTimer)
  scrollTimer = setTimeout(saveVisibleParagraph, 400)
}
watch([showEnglish, showChinese], async () => {
  // 单双语切换会改变前面各段的高度，排版后让当前段落留在原处。
  const first = visibleParagraph()
  const top = first?.getBoundingClientRect().top
  if (first) paragraph = Number(first.dataset.paragraph)
  savePosition()
  if (!first || top === undefined) return
  await nextTick()
  if (!article.value?.contains(first)) return
  const rect = first.getBoundingClientRect()
  // 长段落切成单语后可能只剩几行，至少保留段末一行可读。
  const shift = rect.top - Math.max(top, toolbarHeight() + 48 - rect.height)
  if (shift) window.scrollBy(0, shift)
})
const loading = ref(true)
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
async function load(nextChapter: number, nextPage: number, focus = true, anchor?: number): Promise<void> {
  clearTimeout(scrollTimer)
  scrollTimer = undefined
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
    const first = result.paragraphs[0]?.order ?? 1
    paragraph = anchor && result.paragraphs.some(p => p.order === anchor) ? anchor : first
    loading.value = false
    savePosition()
    await nextTick()
    if (controller.signal.aborted) return
    article.value?.style.setProperty('--reader-clearance', toolbarHeight() + 'px')
    if (focus) heading.value?.focus()
    if (paragraph !== first) {
      article.value?.querySelector<HTMLElement>(`[data-paragraph="${paragraph}"]`)?.scrollIntoView?.({ block: 'start' })
    }
  } catch (e) {
    if (controller.signal.aborted) return
    if (!data.value && nextChapter !== 1 && e instanceof ApiError && e.code === 'CHAPTER_NOT_FOUND') {
      return load(1, 1, focus)
    }
    error.value = errorText(e)
  } finally { if (!controller.signal.aborted) loading.value = false }
}
onMounted(async () => {
  const saved = await restore()
  if (disposed) return
  if (saved) {
    showEnglish.value = saved.language !== 'zh'
    showChinese.value = saved.language !== 'en'
    chapter.value = saved.chapter
    page.value = Math.ceil(saved.paragraph / readerPageSize)
  }
  await load(chapter.value, page.value, false, saved?.paragraph)
  if (!disposed) {
    window.addEventListener('scroll', onScroll, { passive: true })
    window.addEventListener('pagehide', saveVisibleParagraph)
  }
})
onScopeDispose(() => {
  if (scrollTimer !== undefined) saveVisibleParagraph()
  disposed = true
  request?.abort()
  window.removeEventListener('scroll', onScroll)
  window.removeEventListener('pagehide', saveVisibleParagraph)
})
</script>
<template>
  <section class="reader panel">
    <div ref="tools" class="reader-tools"><h2><BookOpen :size="21" />{{ t('双语预览') }}</h2>
      <div v-if="data" ref="languages" class="reader-languages">
        <label><input v-model="showEnglish" type="checkbox" :disabled="!showChinese">{{ t('显示英文') }}</label>
        <label><input v-model="showChinese" type="checkbox" :disabled="!showEnglish">{{ t('显示中文') }}</label>
      </div>
      <slot />
    </div>
    <p v-if="syncIssue" role="status" class="reader-sync">
      {{ syncIssue === 'conflict' ? t('其他设备已更新进度，请重新打开本书继续同步。') : t('阅读进度暂未同步，仍可继续阅读。') }}
    </p>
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
    <article v-else-if="data" ref="article" class="reader-body">
      <h3 ref="heading" tabindex="-1">{{ current?.title }}</h3>
      <div v-for="p in data.paragraphs" :key="p.order" :data-paragraph="p.order" class="pair" :class="{ bilingual: showEnglish && showChinese }">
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
