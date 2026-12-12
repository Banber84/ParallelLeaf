// @contributor QiHao
import { createRouter, createWebHistory } from 'vue-router'
import { useSession } from '../composables/useSession'
import { watchEffect } from 'vue'
import { t, type Message } from '../i18n/messages'
import AccountView from '../views/AccountView.vue'
import SettingsView from '../views/SettingsView.vue'
import AuthView from '../views/AuthView.vue'
import HistoryView from '../views/HistoryView.vue'
import UploadView from '../views/UploadView.vue'
import DetailView from '../views/DetailView.vue'
import PreviewView from '../views/PreviewView.vue'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/jobs' },
    { path: '/login', name: 'login', component: AuthView, meta: { public: true, title: '登录' } },
    { path: '/forgot-password', name: 'recover', component: AuthView, meta: { public: true, title: '找回密码' } },
    { path: '/register', name: 'register', component: AuthView, meta: { public: true, title: '注册' } },
    { path: '/account', name: 'account', component: AccountView, meta: { title: '账号管理' } },
    { path: '/settings', name: 'settings', component: SettingsView, meta: { shared: true, title: '设置' } },
    { path: '/jobs', component: HistoryView, meta: { title: '我的翻译' } },
    { path: '/jobs/new', component: UploadView, meta: { title: '新建任务' } },
    { path: '/jobs/:jobId', component: DetailView, props: true, meta: { title: '任务详情' } },
    { path: '/jobs/:jobId/preview', name: 'preview', component: PreviewView, props: true, meta: { title: '双语预览' } },
    { path: '/:pathMatch(.*)*', redirect: '/jobs' },
  ],
  scrollBehavior: (_to, _from, saved) => saved ?? { top: 0 },
})

export function returnTarget(value: unknown) {
  return typeof value === 'string' && (value === '/account' || /^\/jobs(?:\/[\w-]+(?:\/preview)?)?$/.test(value)) ? value : '/jobs'
}
router.beforeEach(async to => {
  const { user, restore, restoreError } = useSession()
  await restore()
  if (to.meta.shared || restoreError.value) return true
  if (!to.meta.public && !user.value) return { name: 'login', query: { next: to.path } }
  if (to.meta.public && user.value) return returnTarget(to.query.next)
})
watchEffect(() => {
  const title = router.currentRoute.value.meta.title as Message | undefined
  if (title) document.title = t(title) + ' · ParallelLeaf'
})
window.addEventListener('session-expired', () => {
  useSession().clear()
  const current = router.currentRoute.value
  if (!current.meta.public && !current.meta.shared) void router.replace({ name: 'login', query: { next: current.path } })
})
