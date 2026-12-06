<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { locale } from '../composables/usePreferences'
import { computed, onMounted, onScopeDispose, ref } from 'vue'
import { ArrowRight, BookOpen, ChevronRight, LibraryBig, Plus } from '@lucide/vue'
import { history, type JobSummary } from '../api/jobs'
import { errorText } from '../api/client'
import JobStatus from '../components/JobStatus.vue'

const items = ref<JobSummary[]>([])
const cursor = ref<string | null>(null)
const busy = ref(false)
const error = ref('')
const scope = new AbortController()
const date = computed(() => new Intl.DateTimeFormat(locale.value, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await history(cursor.value, scope.signal)
    if (!scope.signal.aborted) {
      items.value.push(...result.items)
      cursor.value = result.nextCursor
    }
  } catch (e) { if (!scope.signal.aborted) error.value = errorText(e) }
  finally { busy.value = false }
}
onMounted(load)
onScopeDispose(() => scope.abort())
</script>

<template>
  <header class="page-heading"><div><h1>{{ t('我的翻译') }}</h1><p class="intro">{{ t('查看翻译进度，继续阅读已完成的双语书。') }}</p></div>
    <RouterLink v-if="items.length" class="primary" to="/jobs/new"><Plus :size="17" />{{ t('新建任务') }}</RouterLink>
  </header>
  <section v-if="items.length" class="library" :aria-label="t('翻译历史')">
    <RouterLink v-for="item in items" :key="item.jobId" :to="'/jobs/' + item.jobId" class="book-row">
      <span class="book-icon"><BookOpen :size="22" /></span>
      <div class="row-title"><strong>{{ item.title }}</strong><small>{{ t('英语 → 中文') }} · <time :datetime="item.createdAt">{{ date.format(new Date(item.createdAt)) }}</time></small></div>
      <JobStatus :status="item.status" /><ChevronRight class="row-arrow" :size="18" />
    </RouterLink>
  </section>
  <section v-else-if="!busy && !error" class="empty-state">
    <div class="empty-icon"><LibraryBig :size="42" :stroke-width="1.3" /></div>
    <h2>{{ t('书架上还没有译本') }}</h2><p>{{ t('选择一本英文原书，开始你的第一份翻译。') }}</p>
    <RouterLink class="primary" to="/jobs/new">{{ t('选择第一本书') }}<ArrowRight :size="17" /></RouterLink>
  </section>
  <p v-if="busy" role="status">{{ t('正在读取任务…') }}</p>
  <div v-if="error" class="notice error" role="alert">{{ error }} <button @click="load">{{ t('重试') }}</button></div>
  <button v-else-if="cursor" class="more" :disabled="busy" @click="load">{{ t('加载更多') }}</button>
</template>
