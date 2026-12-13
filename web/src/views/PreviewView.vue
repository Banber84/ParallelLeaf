<!-- @contributor QiHao -->
<script setup lang="ts">
import { ArrowLeft, ArrowRight } from '@lucide/vue'
import { useRouter } from 'vue-router'
import BilingualPreview from '../components/BilingualPreview.vue'
import { useJobPolling } from '../composables/useJobPolling'
import { t } from '../i18n/messages'

const fromLibrary = useRouter().options.history.state?.fromLibrary === true
const props = defineProps<{ jobId: string }>()
const { job, error, missing, refresh } = useJobPolling(props.jobId)
</script>

<template>
  <nav class="preview-nav" :aria-label="t('阅读预览')">
    <RouterLink class="back" :to="fromLibrary ? '/jobs' : '/jobs/' + jobId">
      <ArrowLeft :size="16" aria-hidden="true" />{{ t(fromLibrary ? '返回我的翻译' : '返回任务详情') }}
    </RouterLink>
    <RouterLink class="preview-target" :to="fromLibrary ? '/jobs/' + jobId : '/jobs'">
      {{ t(fromLibrary ? '任务详情' : '我的翻译') }}<ArrowRight :size="16" aria-hidden="true" />
    </RouterLink>
  </nav>
  <h1 v-if="missing">{{ t('无法访问此任务') }}</h1>
  <div v-else-if="error" class="notice error" role="alert">{{ error }} <button @click="refresh">{{ t('重试') }}</button></div>
  <p v-else-if="!job" role="status">{{ t('正在读取任务…') }}</p>
  <template v-else>
    <h1>{{ job.title }}</h1>
    <BilingualPreview v-if="job.status === 'succeeded'" :job-id="jobId" />
    <p v-else class="notice" role="status">{{ t('此任务尚无可读成品。') }}</p>
  </template>
</template>

<style scoped>
.preview-nav { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 18px; }
.preview-nav a {
  display: inline-flex; align-items: center; gap: 6px; min-height: 44px; margin: 0;
  font-weight: 600; line-height: 1.4; text-decoration: none;
}
.preview-nav a:hover { text-decoration: underline; }
.preview-nav svg { flex: none; }
.preview-target { text-align: right; }
@media (max-width: 480px) {
  .preview-nav { font-size: .9rem; margin-bottom: 12px; }
}
</style>
