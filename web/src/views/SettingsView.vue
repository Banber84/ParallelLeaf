<!-- @contributor QiHao -->
<script setup lang="ts">
import { ArrowLeft, Check, Moon, Sun } from '@lucide/vue'
import { useRoute } from 'vue-router'
import { theme, locale } from '../composables/usePreferences'
import { useSession } from '../composables/useSession'
import { t } from '../i18n/messages'
import BrandMark from '../components/BrandMark.vue'

const { user } = useSession()
const route = useRoute()
const themes = [
  { value: 'light', label: '浅色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
] as const
const languages = [
  { value: 'zh-CN', label: '简体中文' },
  { value: 'en', label: 'English' },
] as const
</script>

<template>
  <div :class="{ 'guest-settings': !user }">
    <header v-if="!user" class="auth-header">
      <BrandMark />
      <RouterLink class="settings-return" :to="{ name: route.query.from === 'register' ? 'register' : 'login', query: { next: route.query.next } }">
        <ArrowLeft :size="16" />{{ route.query.from === 'register' ? t('返回注册') : t('返回登录') }}
      </RouterLink>
    </header>
    <div class="settings-body">
      <header class="page-heading"><div><h1>{{ t('设置') }}</h1>
        <p class="intro">{{ t('设置保存在当前浏览器中。') }}</p>
      </div></header>
      <section class="preferences panel">
        <fieldset><legend>{{ t('外观') }}</legend>
          <div class="option-grid">
            <label v-for="item in themes" :key="item.value" class="option">
              <input v-model="theme" type="radio" name="theme" :value="item.value" />
              <span class="option-body"><component :is="item.icon" :size="20" />
                {{ t(item.label) }}<Check class="option-check" :size="17" aria-hidden="true" />
              </span>
            </label>
          </div>
        </fieldset>
        <fieldset><legend>{{ t('界面语言') }}</legend>
          <div class="option-grid">
            <label v-for="item in languages" :key="item.value" class="option" :lang="item.value">
              <input v-model="locale" type="radio" name="locale" :value="item.value" />
              <span class="option-body">{{ item.label }}<Check class="option-check" :size="17" aria-hidden="true" /></span>
            </label>
          </div>
        </fieldset>
      </section>
    </div>
  </div>
</template>
