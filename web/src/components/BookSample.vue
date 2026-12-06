<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { BookOpen } from '@lucide/vue'
</script>
<template>
  <figure class="sample">
    <div class="still-life" role="img" :aria-label="t('样书《The Harbor Notebook》封面，金色日轮落在港湾上')">
      <div class="sunlight"></div>
      <div class="book-shadow"></div>
      <div class="hardcover">
        <div class="cover-title" lang="en">The<br>Harbor<br><em>Notebook</em></div>
        <div class="cover-subtitle">港 湾 手 记</div>
        <div class="cover-art"><i class="sun"></i><i class="headland"></i><i class="water"></i></div>
      </div>
    </div>
    <figcaption>
      <span class="sample-label"><BookOpen :size="16" /> {{ t('样书 · 双语预览') }}</span>
      <p lang="en">At dawn the harbor was the color of slate.</p>
      <p lang="zh-CN">拂晓时分，港湾呈现出石板般的青灰色。</p>
    </figcaption>
  </figure>
</template>
