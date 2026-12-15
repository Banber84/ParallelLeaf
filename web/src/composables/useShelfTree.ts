// @contributor QiHao
import { computed, ref, shallowReactive, shallowRef, watch } from 'vue'
import { history, type JobSummary } from '../api/jobs'
import { branchCount } from '../components/HistoryTree.vue'
import { useJobTrash } from './useJobTrash'
import { useSession } from './useSession'

// 会话内只缓存任务编号、总数和枝条位置。书名、任务状态和轮询都留给历史页。
const { user } = useSession()
const owner = computed(() => user.value?.userId)
const branches = shallowRef(shallowReactive(new Map<string, number>()))
const loaded = shallowRef(new Set<string>())
const trashed = shallowRef(new Set<string>())
const total = ref<number>()
let ready = false
let pending: { request: Promise<void>; controller: AbortController } | undefined

// 资料更新会替换账号对象，只有登录身份变化时才重建书架。
watch(owner, () => {
  pending?.controller.abort()
  pending = undefined
  ready = false
  branches.value = shallowReactive(new Map<string, number>())
  loaded.value = new Set()
  trashed.value = new Set()
  total.value = undefined
}, { flush: 'sync' })

const shelfCount = computed(() => {
  let count = 0
  for (const id of loaded.value) if (!trashed.value.has(id)) count++
  // 其他设备可能已永久删除部分任务，核对完所有分页前至少保留当前书架的实际数量。
  return Math.max(count, (total.value ?? 0) - trashed.value.size)
})

const colored = computed(() => {
  const occupied = new Set<number>()
  const reserved = new Set<number>()
  const limit = Math.min(branchCount, shelfCount.value)
  // 优先点亮当前页和已加载过的任务，再为尚未加载的任务预留颜色。
  for (const id of loaded.value) {
    if (!trashed.value.has(id)) occupied.add(branches.value.get(id)!)
  }
  for (const [id, index] of branches.value) {
    if (trashed.value.has(id)) reserved.add(index)
    else if (occupied.size < limit) occupied.add(index)
  }
  for (let i = 0; occupied.size < limit && i < branchCount; i++) {
    if (!reserved.has(i)) occupied.add(i)
  }
  for (const index of reserved) {
    if (occupied.size >= limit) break
    occupied.add(index)
  }
  return occupied
})

function branchUsage() {
  const usage = Array<number>(branchCount).fill(0)
  for (const index of branches.value.values()) usage[index]++
  return usage
}

const nextBranch = computed(() => {
  const usage = branchUsage()
  // 尚未加载的任务也已点亮了叶片。新书优先使用未着色的空位，满冠后均匀复用。
  if (colored.value.size < branchCount) {
    for (const index of colored.value) usage[index] = Infinity
  }
  return usage.indexOf(Math.min(...usage))
})

function markCreated(jobId: string) {
  const branch = branches.value.get(jobId) ?? nextBranch.value
  if (!owner.value || branches.value.has(jobId)) return branch
  branches.value.set(jobId, branch)
  loaded.value = new Set(loaded.value).add(jobId)
  if (total.value !== undefined) total.value++
  return branch
}

export function useShelfTree(onRemovedElsewhere?: (id: string) => void) {
  const account = owner.value
  const { ids, ...trash } = useJobTrash(onRemovedElsewhere)
  watch(ids, value => {
    if (owner.value === account) trashed.value = value
  }, { immediate: true, flush: 'sync' })

  function syncHistory(items: JobSummary[], count: number | undefined, complete: boolean) {
    if (account !== owner.value) return
    const jobs = new Set(items.map(job => job.jobId))
    // 首次直接打开新建页时，创建请求可能早于历史查询完成。
    if (!ready) {
      for (const id of loaded.value) {
        if (jobs.has(id)) continue
        jobs.add(id)
        if (count !== undefined) count++
      }
    }
    if (complete) {
      for (const id of branches.value.keys()) if (!jobs.has(id)) branches.value.delete(id)
      trash.forget([...trashed.value].filter(id => !jobs.has(id)))
    }
    const usage = branchUsage()
    for (const id of jobs) {
      if (branches.value.has(id)) continue
      const index = usage.indexOf(Math.min(...usage))
      branches.value.set(id, index)
      usage[index]++
    }
    loaded.value = jobs
    total.value = count
    ready = true
  }

  // 辅助页面只补一次首页。请求失败时保留灰色树，不打断资料修改或上传。
  async function ensureLoaded() {
    if (!account || account !== owner.value || ready) return
    if (pending) return pending.request
    const controller = new AbortController()
    const request = history(null, controller.signal).then(result => {
      if (!controller.signal.aborted && !ready) syncHistory(result.items, result.total, !result.nextCursor)
    }).catch(() => {}).finally(() => {
      if (pending?.controller === controller) pending = undefined
    })
    pending = { request, controller }
    return request
  }

  return { ...trash, branches, colored, trashed, shelfCount, nextBranch, markCreated, ensureLoaded, syncHistory }
}
