<!-- @contributor QiHao -->
<script setup lang="ts">
import { t, type Message } from '../i18n/messages'
import type { Status } from '../api/jobs'
const statusLabels: Record<Status, Message> = {
  pending: '等待处理', running: '处理中', failed: '处理失败', succeeded: '已完成',
}
defineProps<{ status: Status }>()
</script>
<template><span class="status-pill" :class="status"><i aria-hidden="true"></i>{{ t(statusLabels[status]) }}</span></template>
