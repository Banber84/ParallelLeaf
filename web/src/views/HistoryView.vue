<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { locale } from '../composables/usePreferences'
import { computed, onMounted, onScopeDispose, ref, watch } from 'vue'
import { ArrowRight, BookOpen, ChevronRight, LibraryBig, Plus } from '@lucide/vue'
import { deleteJob, detail, history, type JobSummary } from '../api/jobs'
import { ApiError, errorText } from '../api/client'
import JobStatus from '../components/JobStatus.vue'

const items = ref<JobSummary[]>([])
const cursor = ref<string | null>(null)
const busy = ref(false)
const error = ref('')
const deleting = ref('')
const deleteError = ref<{ id: string; message: string }>()
const scope = new AbortController()
const date = computed(() => new Intl.DateTimeFormat(locale.value, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))
const activeJobs = computed(() => items.value.filter(item => item.status === 'running' || item.status === 'pending'))
// 只查询已加载列表中的活动任务，保留列表顺序与分页游标。
watch(() => activeJobs.value.length > 0, (active, _, cleanup) => {
  if (!active) return
  const controller = new AbortController()
  let timer = setTimeout(refreshStatuses, 2000)
  cleanup(() => { clearTimeout(timer); controller.abort() })
  async function refreshStatuses() {
    for (const item of activeJobs.value) {
      if (controller.signal.aborted) return
      try {
        const updated = await detail(item.jobId, controller.signal)
        if (!controller.signal.aborted) item.status = updated.status
      } catch (e) {
        if (controller.signal.aborted) return
        if (e instanceof ApiError && e.code === 'JOB_NOT_FOUND') {
          items.value = items.value.filter(job => job.jobId !== item.jobId)
          if (!items.value.length && cursor.value) await load()
        }
        // 临时连接错误保留当前状态，在下一轮查询时恢复。
      }
    }
    if (!controller.signal.aborted && activeJobs.value.length) timer = setTimeout(refreshStatuses, 2000)
  }
})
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
async function remove(item: JobSummary) {
  if (deleting.value || !window.confirm(t('永久删除《{title}》？原书、译文和成品将一起删除。', { title: item.title }))) return
  deleting.value = item.jobId
  deleteError.value = undefined
  try {
    await deleteJob(item.jobId, scope.signal)
  } catch (e) {
    if (scope.signal.aborted) return
    if (!(e instanceof ApiError && e.status === 404 && e.code === 'JOB_NOT_FOUND')) {
      deleteError.value = { id: item.jobId, message: errorText(e) }
      return
    }
  } finally {
    deleting.value = ''
  }
  items.value = items.value.filter(job => job.jobId !== item.jobId)
  if (!items.value.length && cursor.value && !scope.signal.aborted) await load()
}
onMounted(load)
onScopeDispose(() => scope.abort())
</script>

<template>
  <header class="page-heading"><div><h1>{{ t('我的翻译') }}</h1><p class="intro">{{ t('查看翻译进度，继续阅读已完成的双语书。') }}</p></div>
    <RouterLink v-if="items.length" class="primary" to="/jobs/new"><Plus :size="17" />{{ t('新建任务') }}</RouterLink>
  </header>
  <section v-if="items.length" class="library" :aria-label="t('翻译历史')">
    <div v-for="item in items" :key="item.jobId" class="library-entry">
      <RouterLink :to="'/jobs/' + item.jobId" class="book-row">
        <span class="book-icon"><BookOpen :size="22" /></span>
        <div class="row-title"><strong>{{ item.title }}</strong><small>{{ t('英语 → 中文') }} · <time :datetime="item.createdAt">{{ date.format(new Date(item.createdAt)) }}</time></small></div>
        <JobStatus :status="item.status" /><ChevronRight class="row-arrow" :size="18" />
      </RouterLink>
      <div class="history-actions">
        <RouterLink v-if="item.status === 'succeeded'" class="preview-link" :to="{ path: '/jobs/' + item.jobId + '/preview', state: { fromLibrary: true } }">
          {{ t('阅读预览') }}
        </RouterLink>
        <button type="button" class="delete-job" :disabled="!!deleting" @click="remove(item)">
          {{ deleting === item.jobId ? t('删除中…') : t('删除') }}
        </button>
      </div>
      <p v-if="deleteError?.id === item.jobId" class="error history-error" role="alert">{{ deleteError.message }}</p>
    </div>
  </section>
  <section v-else-if="!busy && !error && !cursor" class="empty-state">
    <div class="empty-icon"><LibraryBig :size="42" :stroke-width="1.3" /></div>
    <h2>{{ t('书架上还没有译本') }}</h2><p>{{ t('选择一本英文原书，开始你的第一份翻译。') }}</p>
    <RouterLink class="primary" to="/jobs/new">{{ t('选择第一本书') }}<ArrowRight :size="17" /></RouterLink>
  </section>
  <p v-if="busy" role="status">{{ t('正在读取任务…') }}</p>
  <div v-if="error" class="notice error" role="alert">{{ error }} <button @click="load">{{ t('重试') }}</button></div>
  <button v-else-if="cursor" class="more" :disabled="busy" @click="load">{{ t('加载更多') }}</button>
</template>
