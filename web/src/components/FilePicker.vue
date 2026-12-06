<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { onMounted, onScopeDispose, ref } from 'vue'
import { FileUp } from '@lucide/vue'
const props = defineProps<{ disabled: boolean; hasFile: boolean }>()
const emit = defineEmits<{ select: [file: File] }>()
const dragging = ref(false)
const input = ref<HTMLInputElement>()
function choose(files?: FileList | null) {
  if (!props.disabled && files?.[0]) emit('select', files[0])
}
function paste(e: ClipboardEvent) {
  if (e.clipboardData?.files.length) {
    e.preventDefault()
    choose(e.clipboardData.files)
  }
}
onMounted(() => window.addEventListener('paste', paste))
onScopeDispose(() => window.removeEventListener('paste', paste))
</script>
<template>
  <div class="drop-zone" :class="{ dragging }" @dragover.prevent="dragging = !disabled"
    @dragleave="dragging = false" @drop.prevent="dragging = false; choose($event.dataTransfer?.files)">
    <FileUp :size="35" :stroke-width="1.4" />
    <strong>{{ t('拖入或粘贴英文电子书') }}</strong><small>{{ t('UTF-8 TXT、EPUB 或有文字层的 PDF') }}</small>
    <input ref="input" hidden type="file" accept=".txt,.epub,.pdf" :disabled="disabled" @change="choose(input?.files); if (input) input.value = ''" />
    <button type="button" :disabled="disabled" @click="input?.click()">{{ hasFile ? t('更换文件') : t('选择文件') }}</button>
  </div>
</template>
