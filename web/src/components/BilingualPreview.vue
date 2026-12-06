<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { computed, nextTick, onMounted, onScopeDispose, ref } from 'vue'
import { BookOpen, ChevronLeft, ChevronRight } from '@lucide/vue'
import { preview } from '../api/jobs'
import { errorText } from '../api/client'

const props = defineProps<{ jobId: string }>()
const data = ref<Awaited<ReturnType<typeof preview>>>()
const chapter = ref(1)
const page = ref(1)
const loading = ref(false)
const error = ref('')
const heading = ref<HTMLElement>()
const title = computed(() => data.value?.chapters.find(c => c.order === data.value?.chapter)?.title)
let request: AbortController | undefined
async function load(nextChapter: number, nextPage: number, focus = true) {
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
    data.value = result
    loading.value = false
    if (focus) {
      await nextTick()
      if (!controller.signal.aborted) heading.value?.focus()
    }
  } catch (e) {
    if (!controller.signal.aborted) error.value = errorText(e)
  } finally { if (!controller.signal.aborted) loading.value = false }
}
onMounted(() => load(1, 1, false))
onScopeDispose(() => request?.abort())
</script>
<template>
  <section class="reader panel">
    <div class="reader-tools"><h2><BookOpen :size="21" />{{ t('双语预览') }}</h2>
      <label v-if="data" class="chapter-select">{{ t('章节') }}
        <select :value="chapter" @change="load(Number(($event.target as HTMLSelectElement).value), 1)">
          <option v-for="c in data.chapters" :key="c.order" :value="c.order">{{ c.title }}</option>
        </select>
      </label>
    </div>
    <p v-if="loading" role="status">{{ t('正在读取章节…') }}</p>
    <p v-else-if="error" class="error" role="alert">{{ error }} <button @click="load(chapter, page)">{{ t('重试') }}</button></p>
    <article v-else-if="data" class="reader-body">
      <h3 ref="heading" tabindex="-1">{{ title }}</h3>
      <div v-for="p in data.paragraphs" :key="p.order" class="pair">
        <p lang="en">{{ p.source }}</p><p lang="zh-CN">{{ p.target }}</p>
      </div>
      <nav v-if="data.pages > 1" class="pagination" :aria-label="t('章节分页')">
        <button :disabled="page <= 1" @click="load(chapter, page - 1)"><ChevronLeft />{{ t('上一页') }}</button>
        <span>{{ page }} / {{ data.pages }}</span>
        <button :disabled="page >= data.pages" @click="load(chapter, page + 1)">{{ t('下一页') }}<ChevronRight /></button>
      </nav>
    </article>
  </section>
</template>
