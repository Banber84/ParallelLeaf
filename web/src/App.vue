<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from './i18n/messages'
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { LibraryBig, Plus, Settings, LogOut } from '@lucide/vue'
import { auth } from './api/auth'
import { errorText } from './api/client'
import BrandMark from './components/BrandMark.vue'
import { useLoginTransition } from './composables/useLoginTransition'
import { usePageTransition } from './composables/usePageTransition'
import { useSession } from './composables/useSession'
import { returnTarget } from './router'

const route = useRoute()
const router = useRouter()
const { user, clear, restore, restoreError } = useSession()
const { workspace, leaveLogin } = useLoginTransition()
const page = usePageTransition()
const busy = ref(false)
const message = ref('')
async function logout() {
  busy.value = true
  message.value = ''
  try {
    await auth.logout()
    clear()
    await router.replace('/login')
  } catch (error) { message.value = errorText(error) }
  finally { busy.value = false }
}
async function reconnect() {
  busy.value = true
  try {
    await restore()
    if (restoreError.value) return
    if (!user.value && !route.meta.public) await router.replace({ name: 'login', query: { next: route.path } })
    if (user.value && route.meta.public) await router.replace(returnTarget(route.query.next))
  } finally { busy.value = false }
}
</script>

<template>
  <main v-if="restoreError && !route.meta.shared" ref="page" class="connection-page">
    <BrandMark /><h1>{{ t('暂时无法连接书房') }}</h1><p role="alert">{{ restoreError }}</p>
    <button class="primary" :disabled="busy" @click="reconnect">{{ t('重新连接') }}</button> <RouterLink to="/settings">{{ t('设置') }}</RouterLink>
  </main>
  <main v-else-if="user && route.name === 'preview'" class="reading-room">
    <div ref="page"><RouterView :key="route.path + user.userId" /></div>
  </main>
  <Transition v-else :css="false" @leave="leaveLogin">
    <div v-if="user && !route.meta.public" ref="workspace" class="workspace">
      <aside class="rail">
        <RouterLink to="/jobs" class="brand-link" :aria-label="t('ParallelLeaf 我的翻译')"><BrandMark /></RouterLink>
        <nav :aria-label="t('工作区')">
          <RouterLink to="/jobs" :class="{ selected: route.path.startsWith('/jobs') && route.path !== '/jobs/new' }"><LibraryBig />{{ t('我的翻译') }}</RouterLink>
          <RouterLink to="/jobs/new" :class="{ selected: route.path === '/jobs/new' }"><Plus />{{ t('新建任务') }}</RouterLink>
          <RouterLink to="/settings" :class="{ selected: route.meta.shared }"><Settings />{{ t('设置') }}</RouterLink>
        </nav>
        <div class="account">
          <RouterLink to="/account" class="account-link" :aria-label="t('账号管理')" :title="t('账号管理')">
            <span class="avatar">{{ Array.from(user.nickname || user.username)[0] }}</span>
            <span class="account-name">{{ user.nickname || user.username }}</span>
          </RouterLink>
          <button type="button" :disabled="busy" :aria-label="t('退出登录')" :title="t('退出登录')" @click="logout">
            <LogOut :size="18" aria-hidden="true" />
          </button>
          <p v-if="message" role="alert">{{ message }}</p>
        </div>
      </aside>
      <main class="content">
        <div ref="page"><RouterView :key="route.path + user.userId" /></div>
      </main>
    </div>
    <div v-else-if="route.meta.public || route.meta.shared" ref="page" class="guest">
      <RouterView :key="route.name" />
    </div>
  </Transition>
</template>
