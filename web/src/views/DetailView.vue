<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { computed, onScopeDispose, ref } from 'vue'
import { ArrowLeft, BookOpen, Download, RefreshCw } from '@lucide/vue'
import { serviceMessage } from '../i18n/errors'
import { download, retryJob, type Format } from '../api/jobs'
import { ApiError, errorText } from '../api/client'
import { useJobPolling } from '../composables/useJobPolling'
import BilingualPreview from '../components/BilingualPreview.vue'
import JobStatus from '../components/JobStatus.vue'

const props = defineProps<{ jobId: string }>()
const { job, error, missing, refresh } = useJobPolling(props.jobId)
const reusedJob = window.history.state?.reusedJob === true
const retrying = ref(false)
const retryError = ref('')
const downloading = ref<Partial<Record<Format, boolean>>>({})
const fileErrors = ref<Partial<Record<Format, string>>>({})
const scope = new AbortController()
onScopeDispose(() => scope.abort())

const stage = computed(() => {
  if (!job.value) return ''
  if (job.value.status === 'pending') return job.value.stage ? t('已重新排队') : t('等待后台处理')
  if (job.value.status === 'failed') return ({ parsing: t('原书解析失败'), translating: t('翻译失败'), exporting: t('成品生成失败') })[job.value.stage ?? 'translating']
  return ({ parsing: t('正在解析原书'), translating: t('正在翻译段落'), exporting: t('正在生成 EPUB 和 PDF') })[job.value.stage ?? 'parsing']
})
async function retry() {
  if (retrying.value) return
  retrying.value = true
  retryError.value = ''
  try {
    await retryJob(props.jobId, scope.signal)
    if (!scope.signal.aborted) await refresh()
  } catch (e) {
    if (scope.signal.aborted) return
    if (e instanceof ApiError && (e.status === 409 || e.status === 404)) await refresh()
    else retryError.value = errorText(e)
  } finally { retrying.value = false }
}
async function save(format: Format) {
  if (!job.value || downloading.value[format]) return
  downloading.value[format] = true
  fileErrors.value[format] = ''
  try { await download(props.jobId, format, job.value.title, scope.signal) }
  catch (e) { if (!scope.signal.aborted) fileErrors.value[format] = errorText(e) }
  finally { downloading.value[format] = false }
}
</script>
<template>
  <RouterLink class="back" to="/jobs"><ArrowLeft :size="16" />{{ t('我的翻译') }}</RouterLink>
  <h1 v-if="missing">{{ t('无法访问此任务') }}</h1>
  <div v-else-if="error" class="notice error" role="alert">{{ error }} <button @click="refresh">{{ t('重新连接') }}</button></div>
  <p v-else-if="!job" role="status">{{ t('正在读取任务…') }}</p>
  <template v-if="job">
    <p v-if="reusedJob" class="notice" role="status">{{ t('这份文件已有翻译任务，已打开原任务。') }}</p>
    <header class="detail-heading"><JobStatus :status="job.status" /><h1>{{ job.title }}</h1>
      <p class="meta">{{ t('英语 → 中文') }} <span>{{ t('任务 ID') }} · {{ job.jobId }}</span></p></header>
    <template v-if="job.status === 'succeeded'">
      <div class="downloads">
        <div v-for="format in job.formats" :key="format">
        <button :disabled="downloading[format]" @click="save(format)">
          <Download :size="17" />{{ downloading[format] ? t('下载中…') : t('下载') + ' ' + format.toUpperCase() }}
        </button>
        <p v-if="fileErrors[format]" class="error" role="alert">{{ fileErrors[format] }}</p>
      </div></div>
      <BilingualPreview :job-id="jobId">
        <RouterLink class="primary" :to="'/jobs/' + jobId + '/preview'"><BookOpen :size="17" />{{ t('阅读预览') }}</RouterLink>
      </BilingualPreview>
    </template>
    <section v-else class="progress-panel panel">
      <h2 aria-live="polite">{{ stage }}</h2>
      <template v-if="job.total !== null">
        <p>{{ t('已翻译 {done} / {total} 段', { done: job.completed ?? 0, total: job.total }) }}</p>
        <progress v-if="job.total > 0" :aria-label="t('翻译进度')" :value="job.completed" :max="job.total"></progress>
      </template>
      <template v-if="job.status === 'failed'">
        <p class="error">{{ job.error ? serviceMessage(job.error.code, job.error.message) : t('处理失败，请更换文件重试。') }}</p>
        <button v-if="job.error?.retryable" class="primary" :disabled="retrying" @click="retry"><RefreshCw :size="16" />{{ t('重试原任务') }}</button>
        <RouterLink v-else class="primary" to="/jobs/new">{{ t('更换文件') }}</RouterLink>
        <p v-if="retryError" class="error" role="alert">{{ retryError }}</p>
      </template>
      <p v-else class="hint">{{ t('可以关闭此页，稍后从“我的翻译”找回这本书。') }}</p>
    </section>
  </template>
</template>
