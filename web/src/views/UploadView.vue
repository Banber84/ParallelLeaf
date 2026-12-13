<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { inject, onScopeDispose, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowRight, Languages } from '@lucide/vue'
import { ApiError, errorText } from '../api/client'
import { createJob } from '../api/jobs'
import { useUploadCheck } from '../composables/useUploadCheck'
import { writingStage } from '../composables/usePageTransition'
import FilePicker from '../components/FilePicker.vue'

const router = useRouter()
const stage = inject(writingStage, undefined)
const { file, result, checking, error, select, invalidate, clear } = useUploadCheck()
const submitting = ref(false)
const createError = ref('')
const scope = new AbortController()
onScopeDispose(() => scope.abort())
function choose(f: File) {
  createError.value = ''
  void select(f)
}
async function submit() {
  if (!result.value || submitting.value) return
  submitting.value = true
  createError.value = ''
  stage?.value?.prepare()
  try {
    const job = await createJob(result.value.uploadId, scope.signal)
    if (scope.signal.aborted) return
    stage?.value?.accept(job.jobId, job.reused)
    await router.push({ path: '/jobs/' + job.jobId, state: { reusedJob: job.reused } })
  } catch (e) {
    if (scope.signal.aborted) return
    if (e instanceof ApiError && e.code === 'UPLOAD_NOT_FOUND') invalidate()
    else createError.value = errorText(e)
  } finally {
    submitting.value = false
    if (!scope.signal.aborted) stage?.value?.reset()
  }
}
</script>
<template>
  <header class="page-heading upload-heading"><div><h1>{{ t('新建任务') }}</h1><p class="intro">{{ t('选择英文原书，生成可预览和下载的双语版本。') }}</p></div></header>
  <form class="upload-panel panel" @submit.prevent="submit">
    <h2>{{ t('上传原书') }}</h2>
    <FilePicker :disabled="submitting" :has-file="!!file" @select="choose" @clear="clear(); createError = ''">
      <template v-if="file" #default>
        <strong class="chosen-file">{{ file.name }}</strong>
        <div v-if="error" class="error" role="alert">{{ error }}
          <button type="button" class="text-button" @click="choose(file)">{{ t('重新检查') }}</button>
        </div>
        <small v-else role="status">{{ checking ? t('检查中…') : result ? t('检查通过，可提交') : '' }}</small>
      </template>
    </FilePicker>
    <p v-if="createError" class="error" role="alert">{{ createError }}</p>
    <div class="upload-footer">
      <div class="direction"><span><Languages :size="19" />{{ t('翻译方向') }}</span><strong>{{ t('英语') }} <ArrowRight :size="15" /> {{ t('中文') }}</strong></div>
      <button class="primary" :disabled="!result || submitting">{{ submitting ? t('正在创建…') : t('创建任务') }}<ArrowRight :size="16" /></button>
    </div>
  </form>
</template>
