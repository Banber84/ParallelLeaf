<!-- @contributor QiHao -->
<script setup lang="ts">
import { ArrowLeft } from '@lucide/vue'
import BilingualPreview from '../components/BilingualPreview.vue'
import { useJobPolling } from '../composables/useJobPolling'
import { t } from '../i18n/messages'

const fromLibrary = window.history.state?.fromLibrary === true
const props = defineProps<{ jobId: string }>()
const { job, error, missing, refresh } = useJobPolling(props.jobId)
</script>

<template>
  <RouterLink class="back" :to="fromLibrary ? '/jobs' : '/jobs/' + jobId"><ArrowLeft :size="16" />{{ t(fromLibrary ? '返回我的翻译' : '返回任务详情') }}</RouterLink>
  <h1 v-if="missing">{{ t('无法访问此任务') }}</h1>
  <div v-else-if="error" class="notice error" role="alert">{{ error }} <button @click="refresh">{{ t('重试') }}</button></div>
  <p v-else-if="!job" role="status">{{ t('正在读取任务…') }}</p>
  <template v-else>
    <h1>{{ job.title }}</h1>
    <BilingualPreview v-if="job.status === 'succeeded'" :job-id="jobId" />
    <p v-else class="notice" role="status">{{ t('此任务尚无可读成品。') }}</p>
  </template>
</template>
