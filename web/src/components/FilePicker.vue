<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { onMounted, onScopeDispose, ref } from 'vue'
import { FolderOpen } from '@lucide/vue'
const props = defineProps<{ disabled: boolean; hasFile: boolean }>()
const emit = defineEmits<{ select: [file: File]; clear: [] }>()
const dragging = ref(false)
const input = ref<HTMLInputElement>()
function choose(files?: FileList | null) {
  if (!props.disabled && files?.[0]) emit('select', files[0])
}
function browse(event: MouseEvent) {
  if (event.target instanceof Element && !event.target.closest('button,input')) input.value?.click()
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
  <div class="drop-zone" :class="{ dragging }" @click="browse" @dragover.prevent="dragging = !disabled"
    @dragleave="dragging = false" @drop.prevent="dragging = false; choose($event.dataTransfer?.files)">
    <div class="upload-copy">
      <slot>
        <strong>{{ t('拖入或粘贴英文电子书') }}</strong>
        <small>{{ t('UTF-8 TXT、EPUB 或有文字层的 PDF') }}</small>
      </slot>
      <input ref="input" hidden type="file" accept=".txt,.epub,.pdf" :disabled="disabled" @change="choose(input?.files); if (input) input.value = ''" />
      <div class="file-actions">
        <button type="button" :disabled="disabled" @click="input?.click()">
          <FolderOpen :size="19" aria-hidden="true" />{{ hasFile ? t('更换文件') : t('选择文件') }}
        </button>
        <button v-if="hasFile" type="button" class="text-button" :disabled="disabled" @click="emit('clear')">{{ t('取消选择') }}</button>
      </div>
    </div>
    <div class="draft-slot" aria-hidden="true"></div>
  </div>
</template>
