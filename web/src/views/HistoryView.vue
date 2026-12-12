<!-- @contributor QiHao -->
<script setup lang="ts">
import { t } from '../i18n/messages'
import { locale } from '../composables/usePreferences'
import { computed, inject, nextTick, onMounted, onScopeDispose, ref, watch } from 'vue'
import { ArrowRight, BookOpen, ChevronRight, LibraryBig, Plus, RotateCcw, Trash2 } from '@lucide/vue'
import { deleteJob, detail, history, type JobSummary } from '../api/jobs'
import { ApiError, errorText } from '../api/client'
import { useShelfTree } from '../composables/useShelfTree'
import { shelfPosition } from '../composables/useJobLeafTransition'
import HistoryTree, { type LeafMotion } from '../components/HistoryTree.vue'
import JobStatus from '../components/JobStatus.vue'

const items = ref<JobSummary[]>([])
const total = ref<number>()
const cursor = ref<string | null>(null)
const busy = ref(false)
const error = ref('')
const deleting = ref('')
const deleteError = ref<{ id: string; message: string }>()
const scope = new AbortController()
const {
  branches, colored, trashed, shelfCount, syncHistory, setTrashed, storageError, forget, isTrashed,
} = useShelfTree(jobId => {
  const job = items.value.find(item => item.jobId === jobId)
  if (job) void refreshJob(job, scope.signal)
})
const inTrash = ref(false)
const leafMotion = ref<LeafMotion>()
const visible = computed(() => items.value.filter(job => trashed.value.has(job.jobId) === inTrash.value))
const hovered = ref<string>()
const focused = ref<string>()
const desktop = window.matchMedia?.('(min-width: 721px)')
const wide = ref(desktop?.matches ?? window.innerWidth >= 721)
function updateWidth(event: MediaQueryListEvent) { wide.value = event.matches }
desktop?.addEventListener?.('change', updateWidth)
const highlighted = computed(() => {
  const id = hovered.value ?? focused.value
  if (wide.value && !inTrash.value && id && !trashed.value.has(id)) return branches.value.get(id)
})
function leaveEntry(event: MouseEvent) {
  if (event.relatedTarget instanceof Node && (event.currentTarget as Node).contains(event.relatedTarget)) return
  hovered.value = undefined
}
function focusEntry(id: string, event: FocusEvent) {
  if (!(event.target as HTMLElement).matches(':focus-visible')) return
  hovered.value = undefined
  focused.value = id
}
function clearHighlight() {
  hovered.value = undefined
  focused.value = undefined
}
const hasMore = computed(() => !!cursor.value && (!inTrash.value || visible.value.length < trashed.value.size))
const moved = ref<JobSummary>()
let undoTimer: ReturnType<typeof setTimeout> | undefined
const date = computed(() => new Intl.DateTimeFormat(locale.value, { year: 'numeric', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }))
const activeJobs = computed(() => items.value.filter(item => item.status === 'running' || item.status === 'pending'))
async function refreshJob(item: JobSummary, signal: AbortSignal) {
  try {
    const updated = await detail(item.jobId, signal)
    if (!signal.aborted) item.status = updated.status
  } catch (e) {
    // 临时连接错误保留当前状态，仅在服务端确认任务不存在时移除。
    if (!signal.aborted && e instanceof ApiError && e.code === 'JOB_NOT_FOUND') forgetJob(item.jobId)
  }
}
// 只查询已加载列表中的活动任务，保留列表顺序与分页游标。
watch(() => activeJobs.value.length > 0, (active, _, cleanup) => {
  if (!active) return
  const controller = new AbortController()
  let timer = setTimeout(refreshStatuses, 2000)
  cleanup(() => { clearTimeout(timer); controller.abort() })
  async function refreshStatuses() {
    for (const item of activeJobs.value) {
      if (controller.signal.aborted) return
      await refreshJob(item, controller.signal)
    }
    if (!controller.signal.aborted && activeJobs.value.length) timer = setTimeout(refreshStatuses, 2000)
  }
})
// 本地过滤可能使整页不可见。切换列表或移走最后一行时，继续查找到有可见任务的页。
watch(() => !busy.value && !error.value && !visible.value.length && hasMore.value, needed => {
  if (needed) void load()
})
async function load() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  const start = visible.value.length
  const view = inTrash.value
  try {
    do {
      const previousTotal = total.value
      const result = await history(cursor.value, scope.signal)
      if (scope.signal.aborted) return
      items.value.push(...result.items)
      cursor.value = result.nextCursor
      // 翻页期间可能已删除任务，避免旧响应把刚落下的叶子加回来。
      if (total.value === previousTotal) total.value = result.total
      syncHistory(items.value, total.value, !cursor.value)
    } while (view === inTrash.value && hasMore.value && visible.value.length === start)
  } catch (e) { if (!scope.signal.aborted) error.value = errorText(e) }
  finally { busy.value = false }
}
function forgetJob(jobId: string) {
  // 状态轮询与删除请求可能同时确认同一任务已不存在。
  const index = items.value.findIndex(job => job.jobId === jobId)
  if (index === -1) return
  items.value.splice(index, 1)
  branches.value.delete(jobId)
  if (total.value !== undefined) total.value = Math.max(0, total.value - 1)
  if (trashed.value.has(jobId)) {
    forget([jobId])
    leafMotion.value = { jobId, phase: 'fading' }
  }
  syncHistory(items.value, total.value, !cursor.value)
  if (moved.value?.jobId === jobId) moved.value = undefined
}
function changeView(trash: boolean) {
  clearHighlight()
  inTrash.value = trash
  moved.value = undefined
}
function move(item: JobSummary, trash: boolean) {
  if (deleting.value || !setTrashed(item.jobId, trash)) return
  clearHighlight()
  leafMotion.value = { jobId: item.jobId, phase: trash ? 'falling' : 'returning' }
  deleteError.value = undefined
  clearTimeout(undoTimer)
  moved.value = trash ? item : undefined
  if (trash) undoTimer = setTimeout(() => { moved.value = undefined }, 5000)
}
async function purge(item: JobSummary) {
  if (deleting.value || !inTrash.value || !trashed.value.has(item.jobId)) return
  if (!window.confirm(t('永久删除《{title}》？账号中的原书、译文和成品将一并删除，此操作无法撤销。', { title: item.title }))) return
  if (!isTrashed(item.jobId)) return
  deleting.value = item.jobId
  deleteError.value = undefined
  try {
    await deleteJob(item.jobId, scope.signal)
  } catch (e) {
    if (scope.signal.aborted) return
    if (!(e instanceof ApiError && e.status === 404 && e.code === 'JOB_NOT_FOUND')) {
      deleteError.value = { id: item.jobId, message: errorText(e) }
      return
    }
  } finally {
    deleting.value = ''
  }
  if (!scope.signal.aborted) forgetJob(item.jobId)
}
const previous = inject(shelfPosition, undefined)?.()
const library = ref<HTMLElement>()
onMounted(async () => {
  await load()
  if (!previous) return
  // 最多回到离开时所在的分页，避免已删除的任务触发全量查询。
  const selected = () => visible.value.findIndex(item => item.jobId === previous.jobId)
  while (!scope.signal.aborted && !busy.value && !error.value && !inTrash.value && hasMore.value
    && visible.value.length < previous.rows && selected() < 0) await load()
  await nextTick()
  if (scope.signal.aborted || inTrash.value) return
  const bounds = library.value?.children[selected()]?.getBoundingClientRect()
  if (bounds) {
    const top = Math.max(0, Math.min(previous.top, window.innerHeight - bounds.height - 16))
    window.scrollBy(0, bounds.top - top)
  }
})
onScopeDispose(() => {
  desktop?.removeEventListener?.('change', updateWidth)
  clearTimeout(undoTimer)
  scope.abort()
})
</script>

<template>
  <HistoryTree :branches="branches" :colored="colored" :highlighted="highlighted" :trashed="trashed" :motion="leafMotion" />
  <header class="page-heading history-heading"><div><h1>{{ t('我的翻译') }}</h1>
    <p class="intro">{{ inTrash ? t('回收站仅在当前浏览器生效。后台翻译会继续，永久删除会影响所有设备。') : t('查看翻译进度，继续阅读已完成的双语书。') }}</p></div>
    <RouterLink v-if="items.length || inTrash" class="primary" to="/jobs/new"><Plus :size="17" />{{ t('新建任务') }}</RouterLink>
  </header>
  <div class="history-tabs" role="group" :aria-label="t('翻译历史')">
    <button class="show-library" :aria-pressed="!inTrash" @click="changeView(false)">
      <LibraryBig :size="17" aria-hidden="true" />{{ t('书架') }}<span>{{ shelfCount }}</span>
    </button>
    <button class="show-trash" :aria-pressed="inTrash" @click="changeView(true)">
      <Trash2 :size="16" aria-hidden="true" />{{ t('回收站') }}<span>{{ trashed.size }}</span>
    </button>
  </div>
  <p v-if="storageError" class="notice error" role="alert">{{ t('无法读写回收站，请允许浏览器保存本地数据后重试。') }}</p>
  <section v-if="visible.length" ref="library" class="library" :aria-label="inTrash ? t('回收站') : t('翻译历史')">
    <div v-for="item in visible" :key="item.jobId" class="library-entry" :class="{ 'shelf-entry': !inTrash }"
      :data-job-id="item.jobId" :data-branch="branches.get(item.jobId)"
      @mouseenter.capture="hovered = item.jobId" @mouseleave.capture="leaveEntry"
      @focusin="focusEntry(item.jobId, $event)" @focusout="focused = undefined">
      <component :is="inTrash ? 'div' : 'RouterLink'" :to="inTrash ? undefined : '/jobs/' + item.jobId"
        class="book-row">
        <span class="book-icon"><BookOpen :size="22" /></span>
        <div class="row-title"><strong>{{ item.title }}</strong><small>{{ t('英语 → 中文') }} · <time :datetime="item.createdAt">{{ date.format(new Date(item.createdAt)) }}</time></small></div>
        <JobStatus :status="item.status" /><ChevronRight v-if="!inTrash" class="row-arrow" :size="18" aria-hidden="true" />
      </component>
      <div v-if="inTrash" class="history-actions">
        <button class="restore-job" :disabled="!!deleting" @click="move(item, false)">
          <RotateCcw :size="15" aria-hidden="true" />{{ t('恢复') }}
        </button>
        <button class="purge-job" :disabled="!!deleting" @click="purge(item)">
          {{ deleting === item.jobId ? t('删除中…') : t('永久删除') }}
        </button>
      </div>
      <div v-else class="history-actions">
        <RouterLink v-if="item.status === 'succeeded'" class="preview-link"
          :to="{ path: '/jobs/' + item.jobId + '/preview', state: { fromLibrary: true } }">
          {{ t('阅读预览') }}
        </RouterLink>
        <button type="button" class="delete-job" :disabled="!!deleting" @click="move(item, true)">
          {{ t('移入回收站') }}
        </button>
      </div>
      <p v-if="deleteError?.id === item.jobId" class="error history-error" role="alert">{{ deleteError.message }}</p>
    </div>
  </section>
  <section v-else-if="inTrash && !busy && !error && !hasMore" class="empty-state">
    <div class="empty-icon"><Trash2 :size="38" :stroke-width="1.3" /></div>
    <h2>{{ t('回收站是空的') }}</h2>
  </section>
  <section v-else-if="!busy && !error && !hasMore" class="empty-state">
    <div class="empty-icon"><LibraryBig :size="42" :stroke-width="1.3" /></div>
    <h2>{{ t('书架上还没有译本') }}</h2>
    <p v-if="trashed.size">{{ t('可以从回收站恢复任务，也可以新建翻译任务。') }}</p>
    <template v-else>
      <p>{{ t('选择一本英文原书，开始你的第一份翻译。') }}</p>
      <RouterLink class="primary" to="/jobs/new">{{ t('选择第一本书') }}<ArrowRight :size="17" /></RouterLink>
    </template>
  </section>
  <p v-if="busy" role="status">{{ t('正在读取任务…') }}</p>
  <div v-if="error" class="notice error" role="alert">{{ error }} <button @click="load">{{ t('重试') }}</button></div>
  <button v-else-if="hasMore" class="more" :disabled="busy" @click="load">{{ t('加载更多') }}</button>
  <div v-if="moved && trashed.has(moved.jobId)" class="trash-undo" role="status">
    {{ t('已移入本机回收站') }}<button @click="move(moved, false)">{{ t('撤销') }}</button>
  </div>
</template>

<style scoped>
/* 长列表保留一层底色保护文字对比度，同时让背景叶片透过行和按钮。 */
@media (min-width: 721px) {
  .library { --veil: color-mix(in srgb, var(--paper) 55%, transparent); }
  .library .shelf-entry:is(:hover, :focus-within) { background: color-mix(in srgb, var(--soft) 55%, transparent); }
  .library :is(.preview-link, .delete-job) {
    background: color-mix(in srgb, var(--surface) 58%, transparent);
  }
  .library .status-pill { background: color-mix(in srgb, var(--pill-bg) 70%, transparent); }
  .library .status-pill.succeeded { background: color-mix(in srgb, var(--success-bg) 70%, transparent); }
  .library .status-pill.running { background: color-mix(in srgb, var(--running-bg) 70%, transparent); }
  .library .status-pill.failed { background: color-mix(in srgb, var(--failed-bg) 70%, transparent); }
}
</style>
