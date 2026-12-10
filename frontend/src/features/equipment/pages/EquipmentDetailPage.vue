<template>
  <div class="page">
    <!-- 「没有找到这件器械」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="exit.to">{{ exit.label }}</RouterLink>

    <!-- 结果待核实：上次提交（报废、完成维修）没有收到明确结果，只做读取核对，不自动重发 -->
    <NoticeBar v-if="pending" variant="warn" title="结果待核实">
      <p>{{ pendingIntro }}</p>
      <p v-if="pendingRejection">重新提交被拒绝：{{ pendingRejection }}</p>
      <p v-if="pendingNote === 'pending'">刚刚核对过，这次操作还没有生效。</p>
      <p v-else-if="pendingNote === 'failed'">暂时无法查询，请稍后再试。</p>
      <p v-else-if="pendingNote === 'unverifiable'">暂时无法核对这条维修记录，请稍后再试。</p>
      <template #actions>
        <button type="button" class="btn btn-primary" :disabled="busy" @click="verifyPending">
          {{ verifying ? '正在核对…' : '刷新核对' }}
        </button>
        <button type="button" class="btn btn-secondary" :disabled="busy" @click="resubmitPending">
          {{ submitting !== null ? (pending.kind === 'retire' ? '正在报废…' : '正在完成…') : '重新提交' }}
        </button>
      </template>
    </NoticeBar>
    <!-- 动作结果：成功提示与后端明确拒绝的说明；可关闭 -->
    <NoticeBar v-else-if="noticing" :variant="noticing.variant" :title="noticing.title ?? undefined">
      <p>{{ noticing.body }}</p>
      <template #actions>
        <button type="button" class="btn btn-quiet" @click="noticing = null">知道了</button>
      </template>
    </NoticeBar>

    <ErrorState v-if="notFound" title="没有找到这件器械" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exit.to">{{ exit.label }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载器械详情…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="器械详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="器械详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <section class="detail-block equipment-detail" aria-label="器械资料">
        <div class="detail-grid">
          <EquipmentCard :equipment="data" />

          <div class="sheet detail">
            <dl class="kv">
              <dt>资产编号</dt>
              <dd class="num">{{ data.assetCode }}</dd>
              <dt>名称</dt>
              <dd>{{ data.name }}</dd>
              <dt>位置</dt>
              <dd>{{ data.location }}</dd>
              <dt>状态</dt>
              <dd><EquipmentStatusBadge :status="data.status" /></dd>
              <dt>录入时间</dt>
              <dd class="num">{{ formatDateTime(data.createdAt) || '—' }}</dd>
              <dt>更新时间</dt>
              <dd class="num">{{ formatDateTime(data.updatedAt) || '—' }}</dd>
            </dl>
            <div class="detail-actions">
              <!-- 提交或核对在途以及待核实期间动作全部禁用：「修改资料」换成禁用的次按钮并引用共用说明
                   （在途时跟进去会丢掉这次提交的核对时机，待核实时会卸载详情页、丢掉待核实状态），
                   提示条里的「刷新核对」是主按钮；不是这些状态时仍是进入修改页的链接 -->
              <div v-if="isAdmin" class="action">
                <button
                  v-if="actionsLocked"
                  type="button"
                  class="btn btn-secondary"
                  disabled
                  aria-describedby="equipment-actions-note"
                >修改资料</button>
                <RouterLink v-else class="btn btn-primary" :to="editPath">修改资料</RouterLink>
              </div>
              <div class="action">
                <button
                  type="button"
                  class="btn"
                  :class="isAdmin ? 'btn-secondary' : 'btn-primary'"
                  :disabled="!canReport"
                  :aria-describedby="!canReport ? (actionsLocked ? 'equipment-actions-note' : 'equipment-report-note') : undefined"
                  @click="goFaultReport"
                >报修</button>
                <p v-if="!canReport && reportNote" id="equipment-report-note" class="action-note">{{ reportNote }}</p>
              </div>
              <div v-if="isAdmin" class="action">
                <button
                  type="button"
                  class="btn btn-danger"
                  :disabled="!canRetire"
                  :aria-describedby="!canRetire ? (actionsLocked ? 'equipment-actions-note' : 'equipment-retire-note') : undefined"
                  @click="confirmingRetire = true"
                >报废</button>
                <p v-if="!canRetire && retireNote" id="equipment-retire-note" class="action-note">{{ retireNote }}</p>
              </div>
              <!-- 三枚禁用按钮都指这句说明；任何状态下都不渲染空的说明节点。按状态二选一：
                   提交或核对在途时说明动作锁到这次操作结束，待核实时说明要先刷新核对。 -->
              <p v-if="actionsLocked" id="equipment-actions-note" class="action-note">
                {{ busy ? '正在提交或核对，完成前不能修改资料、报修或报废。' : '上次操作结果待核实，核实完成前不能修改资料、报修或报废，请先刷新核对。' }}
              </p>
            </div>
          </div>
        </div>
        <p class="footnote">时间按浏览器时区显示。</p>
      </section>

      <section v-if="isAdmin" class="related-block" :aria-labelledby="maintenanceTitle">
        <h2 :id="maintenanceTitle" class="section-title">维修记录</h2>
        <LoadingState v-if="maintenancePending" message="正在加载维修记录…" />
        <ErrorState
          v-else-if="maintenanceError && !maintenanceData"
          title="维修记录加载失败"
          :message="loadFailureMessage(maintenanceError)"
          retryable
          retry-label="重试"
          @retry="refetchMaintenance()"
        />
        <template v-else-if="maintenanceData">
          <ErrorState
            v-if="maintenanceError"
            title="维修记录刷新失败"
            :message="loadFailureMessage(maintenanceError)"
            retryable
            retry-label="重试"
            @retry="refetchMaintenance()"
          />
          <EmptyState
            v-if="maintenanceSettled && maintenanceData.items.length === 0"
            title="还没有维修记录"
            message="这件器械还没有报修记录，报修后会显示在这里。"
          />
          <template v-else>
            <div class="sheet equipment-maintenance-sheet">
              <MaintenanceTable :rows="maintenanceData.items" :locked="actionsLocked" @finish="confirmingFinish = $event" />
            </div>
            <PaginationBar
              :page="maintenanceData.page"
              :page-size="maintenanceData.pageSize"
              :total="maintenanceData.total"
              noun="条记录"
              @update:page="changeMaintenancePage"
              @update:page-size="changeMaintenancePageSize"
            />
          </template>
        </template>
      </section>
    </template>

    <ConfirmDialog
      v-if="confirmingRetire"
      v-model:open="confirmingRetire"
      title="报废这件器械？"
      :message="`将报废「${data?.name ?? ''}」（资产编号 ${data?.assetCode ?? ''}）。报废后不能再报修、完成维修或恢复为可用，维修记录仍然保留。`"
      confirm-label="确认报废"
      danger
      @confirm="retire()"
    />
    <ConfirmDialog
      v-if="confirmingFinish !== null"
      v-model:open="finishOpen"
      title="完成维修？"
      :message="`将把维修记录 ${confirmingFinish} 标记为已完成，器械「${data?.name ?? ''}」恢复为可用。完成后不能撤销。`"
      confirm-label="完成维修"
      @confirm="finish()"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, useId, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import axios from 'axios'
import { useQuery, useQueryClient, type Query } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { isEquipmentView, isMaintenanceView, useEquipmentApi, type EquipmentView, type MaintenanceListParams, type MaintenanceView } from '../api'
import { equipmentEditPath, equipmentFaultReportPath, ADMIN_EQUIPMENT_LIST_PATH } from '../listQuery'
import EquipmentCard from '../components/EquipmentCard.vue'
import EquipmentStatusBadge from '../components/EquipmentStatusBadge.vue'
import MaintenanceTable from '../components/MaintenanceTable.vue'

/** 动作结果提示条：variant 与文案。 */
interface Notice {
  variant: 'ok' | 'info' | 'err'
  title: string | null
  body: string
}

/** 结果待核实的动作：完成维修还要记下核对用的记录编号与点按钮时的分页。 */
type PendingAction = { kind: 'retire' } | { kind: 'finish'; maintenanceId: EntityId; page: number; pageSize: number }

const api = useEquipmentApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const isAdmin = auth.actor?.role === 'admin'
/** 返回入口：管理员从器械管理进来，其他角色从器械列表进来。 */
const exit = isAdmin ? { label: '返回器械管理', to: ADMIN_EQUIPMENT_LIST_PATH } : { label: '返回器械列表', to: '/equipment' }

/** 要查询的器械编号：路由参数不合法时不发请求，页面按「没有找到这件器械」处理。 */
const equipmentId = computed<EntityId | undefined>(() => {
  const param = route.params.equipmentId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// 详情查询键带上当前账号；取消信号交给接口适配。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['equipment', owner, 'detail', equipmentId],
  queryFn: ({ queryKey, signal }) => api.getEquipment(queryKey[3] as EntityId, signal),
  enabled: computed(() => equipmentId.value !== undefined),
})

/** 维修记录的分页是组件内状态；换器械时回到第 1 页。 */
const maintenancePage = ref(1)
const maintenancePageSize = ref(20)
const maintenanceParams = computed<MaintenanceListParams>(() => ({ page: maintenancePage.value, pageSize: maintenancePageSize.value }))
// 维修明细仅管理员可查（服务层对其他角色 403），非管理员不发这个请求、不渲染这一节。
/**
 * 维修记录的占位函数按器械编号生成：查询库只在上一次结果本身是占位数据、且占位函数的引用没变时直接沿用
 * 上一次的占位行、不再调用函数；函数引用随器械编号变化，换器械后就一定会重新做下面的归属判断。
 * 占位数据只在同一账号、同一件器械内沿用：换器械后新请求未返回时不拿上一件的维修行冒充
 * （那些行上的「完成维修」按钮会把新器械编号配上旧记录编号），同一件器械内翻页与改每页条数照旧沿用。
 * 首次挂载还没有上一次查询（previousQuery 为 undefined），直接返回 undefined。
 */
const maintenancePlaceholderData = computed(() => {
  const id = equipmentId.value
  return (previousData: Page<MaintenanceView> | undefined, previousQuery: Query<Page<MaintenanceView>> | undefined) => (
    previousQuery !== undefined && previousQuery.queryKey[1] === owner && previousQuery.queryKey[3] === id ? previousData : undefined
  )
})
const {
  data: maintenanceData, isPending: maintenancePending, error: maintenanceError,
  isPlaceholderData: maintenancePlaceholder, refetch: refetchMaintenance,
} = useQuery<Page<MaintenanceView>>({
  queryKey: ['equipment', owner, 'maintenance', equipmentId, maintenanceParams],
  queryFn: ({ queryKey, signal }) => api.listMaintenance(queryKey[3] as EntityId, queryKey[4] as MaintenanceListParams, signal),
  enabled: computed(() => isAdmin && equipmentId.value !== undefined),
  placeholderData: maintenancePlaceholderData,
})
const maintenanceSettled = computed(() => maintenanceData.value !== undefined && !maintenancePlaceholder.value)

/** 后端对「器械不存在」统一返回 404，编号不合法也归到同一种展示。 */
const notFound = computed(() => equipmentId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

const notFoundMessage = computed(() => {
  if (equipmentId.value !== undefined) return '这件器械的档案不存在，请从器械列表重新进入。'
  return '器械编号应是不以 0 开头的正整数，请从器械列表重新进入。'
})

const editPath = computed(() => (data.value ? equipmentEditPath(data.value.id) : ''))

/**
 * 提交代号：开始一次提交或核实、换器械、卸载时自增；在途请求醒来后代号不一致就丢弃结果，
 * 不写新页面的状态（迟到的成功只让器械查询缓存失效）。
 */
let attempt = 0
/** 页面已卸载：之后请求才成功时只失效缓存。 */
let unmounted = false
/** 核对用的中止控制器：换器械或卸载时中止在途核对，管理员离开后不再翻旧器械的维修记录页。 */
let verifyController: AbortController | null = null

const confirmingRetire = ref(false)
/** 要完成维修的记录编号；null 表示没有打开完成维修的确认框。 */
const confirmingFinish = ref<EntityId | null>(null)
const finishOpen = computed({
  get: () => confirmingFinish.value !== null,
  set: (open: boolean) => { if (!open) confirmingFinish.value = null },
})
const submitting = ref<'retire' | 'finish' | null>(null)
const verifying = ref(false)
/** 结果待核实的动作；进入后四个动作全部禁用，页面只提供核对与重新提交。 */
const pending = ref<PendingAction | null>(null)
/** 待核实面板里的核对说明：unchecked 还没有核对结果，pending 核对到尚未生效，failed 核对本身失败，unverifiable 翻完维修记录都找不到这条记录。 */
const pendingNote = ref<'unchecked' | 'pending' | 'failed' | 'unverifiable'>('unchecked')
/** 待核实面板里「重新提交」被明确拒绝时记下后端原句；后续核对决定这条记录的最终展示。 */
const pendingRejection = ref<string | null>(null)
const noticing = ref<Notice | null>(null)
const busy = computed(() => submitting.value !== null || verifying.value)

const pendingIntro = computed(() => {
  if (pending.value?.kind === 'retire') return '上次提交没有收到明确结果，这件器械可能已经报废。核对只查询器械详情，不会重复提交。'
  if (pending.value?.kind === 'finish') return `上次提交没有收到明确结果，维修记录 ${pending.value.maintenanceId} 可能已经完成。核对只查询维修记录，不会重复提交。`
  return ''
})

/** 结果待核实或提交 / 核对在途时四个动作全部禁用（禁用的原因由待核实提示条自己说明）。 */
const actionsLocked = computed(() => pending.value !== null || busy.value)

/** 报修按器械状态开放：已报废或已有未完成维修时禁用，原因写在按钮下方。 */
const canReport = computed(() => !actionsLocked.value && data.value?.status === 'available')
const reportNote = computed(() => {
  if (actionsLocked.value) return ''
  if (data.value?.status === 'maintenance') return '维修中：这件器械已有未完成的维修，完成后再报修。'
  if (data.value?.status === 'retired') return '已报废的器械不能报修。'
  return ''
})

/** 报废按器械状态开放：维修中（有未完成的维修）或已报废时禁用。 */
const canRetire = computed(() => !actionsLocked.value && data.value?.status === 'available')
const retireNote = computed(() => {
  if (actionsLocked.value) return ''
  if (data.value?.status === 'maintenance') return '器械有未完成的维修，先完成维修再报废。'
  if (data.value?.status === 'retired') return '这件器械已经报废。'
  return ''
})

/** 让当前账号名下的器械查询缓存（列表、详情、维修记录）全部失效。 */
function invalidateEquipment(): void {
  void queryClient.invalidateQueries({ queryKey: ['equipment', owner] })
}

/** 报废成功（或核实到已生效）：写入详情缓存并显示提示条；noticeBody 覆盖默认文案（重新提交被拒后核对到已报废时说明无需重复操作）。 */
function retiredDone(view: EquipmentView, noticeBody?: string): void {
  queryClient.setQueryData(['equipment', owner, 'detail', view.id], view)
  invalidateEquipment()
  if (unmounted) return
  submitting.value = null
  pending.value = null
  pendingNote.value = 'unchecked'
  pendingRejection.value = null
  noticing.value = { variant: 'info', title: '器械已报废', body: noticeBody ?? `「${view.name}」已报废。维修记录仍然可以查看。` }
}

/** 明确被拒绝（403 / 404 / 409 / 422）：显示后端说明，随后失效缓存让页面反映服务端当前状态。 */
function actionRejected(message: string): void {
  invalidateEquipment()
  if (unmounted) return
  submitting.value = null
  pending.value = null
  pendingNote.value = 'unchecked'
  pendingRejection.value = null
  noticing.value = { variant: 'err', title: null, body: message }
}

/**
 * 完成维修成功（或核实到已生效）：失效缓存并显示提示条；完成维修不改器械名称位置，不额外写详情键。
 * 提示只报记录状态，器械当前状态由状态卡显示（完成之后可能又有新报修）。
 */
function finishDone(record: MaintenanceView): void {
  invalidateEquipment()
  if (unmounted) return
  submitting.value = null
  pending.value = null
  pendingNote.value = 'unchecked'
  pendingRejection.value = null
  noticing.value = { variant: 'ok', title: '已完成维修', body: `维修记录 ${record.id} 已标记为已完成。` }
}

/** 从详情进入报修页。 */
function goFaultReport(): void {
  const id = equipmentId.value
  if (!id || !canReport.value) return
  void router.push(equipmentFaultReportPath(id))
}

async function retire(): Promise<void> {
  const id = equipmentId.value
  if (!id || submitting.value !== null || verifying.value) return
  const mine = ++attempt
  submitting.value = 'retire'
  try {
    const view = await api.retireEquipment(id)
    if (mine !== attempt) {
      // 迟到的成功：结果仍算数，失效缓存；不再写页面状态。
      invalidateEquipment()
      return
    }
    if (!isEquipmentView(view)) {
      enterPendingRetire()
      return
    }
    retiredDone(view)
  } catch (error) {
    // 迟到的失败：不写页面状态；结果未知（含取消之外的非 ApiError 异常）时结果可能已在服务端生效，
    // 让器械查询缓存失效，明确拒绝与取消对服务端没有影响，照旧直接返回。
    if (mine !== attempt) {
      if (!axios.isCancel(error) && (!(error instanceof ApiError) || isUnknownOutcome(error))) invalidateEquipment()
      return
    }
    submitting.value = null
    // 会话清除（退出、登录失效、切换账号）会中止在途请求：取消不代表结果未知，不进待核实、不发核对。
    if (axios.isCancel(error)) return
    // 401 与 exit 由全局处理器接管；网络失败、5xx 与 verify 按结果未知进入待核实面板。
    if (!(error instanceof ApiError)) {
      enterPendingRetire()
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        pending.value = { kind: 'retire' }
        pendingNote.value = 'unchecked'
        pendingRejection.value = null
        return
      }
      enterPendingRetire()
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页：不再失效缓存或显示马上被盖掉的提示。
      return
    }
    actionRejected(error.payload.message)
  }
}

function enterPendingRetire(): void {
  submitting.value = null
  pending.value = { kind: 'retire' }
  pendingNote.value = 'unchecked'
  pendingRejection.value = null
  void verifyPending()
}

/** 完成一条维修记录；确认框里的「完成维修」与待核实面板的「重新提交」共用。 */
async function finish(maintenanceId?: EntityId): Promise<void> {
  const id = equipmentId.value
  const record = maintenanceId ?? confirmingFinish.value
  if (!id || record === null || record === undefined || submitting.value !== null || verifying.value) return
  confirmingFinish.value = null
  const mine = ++attempt
  submitting.value = 'finish'
  try {
    const view = await api.finishMaintenance(id, record)
    if (mine !== attempt) {
      // 迟到的成功：结果仍算数，失效缓存；不再写页面状态。
      invalidateEquipment()
      return
    }
    if (!isMaintenanceView(view) || view.equipmentId !== id || view.id !== record || !isCompleted(view)) {
      enterPendingFinish(record)
      return
    }
    finishDone(view)
  } catch (error) {
    // 迟到的失败：不写页面状态；结果未知时结果可能已在服务端生效，让器械查询缓存失效，
    // 明确拒绝与取消照旧直接返回。
    if (mine !== attempt) {
      if (!axios.isCancel(error) && (!(error instanceof ApiError) || isUnknownOutcome(error))) invalidateEquipment()
      return
    }
    submitting.value = null
    // 会话清除（退出、登录失效、切换账号）会中止在途请求：取消不代表结果未知，不进待核实、不发核对。
    if (axios.isCancel(error)) return
    // 401 与 exit 由全局处理器接管；网络失败、5xx 与 verify 按结果未知进入待核实面板。
    if (!(error instanceof ApiError)) {
      enterPendingFinish(record)
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        pending.value = { kind: 'finish', maintenanceId: record, page: maintenancePage.value, pageSize: maintenancePageSize.value }
        pendingNote.value = 'unchecked'
        pendingRejection.value = null
        return
      }
      enterPendingFinish(record)
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页：待核实面板里的重新提交也不再发起核对。
      return
    }
    if (pending.value !== null) {
      // 待核实面板里的重新提交被明确拒绝：原完成可能早已生效、只是器械状态此后又变了（如已报废）。
      // 保留待核实状态并立即重新核对原记录；核对到已完成才按已完成显示，否则面板保留并显示拒绝原因。
      retryRejected(error.payload.message)
      return
    }
    actionRejected(error.payload.message)
  }
}

function enterPendingFinish(maintenanceId: EntityId): void {
  submitting.value = null
  pending.value = { kind: 'finish', maintenanceId, page: maintenancePage.value, pageSize: maintenancePageSize.value }
  pendingNote.value = 'unchecked'
  pendingRejection.value = null
  void verifyPending()
}

/** 待核实面板里的重新提交被明确拒绝：记下后端原句并立即重新核对原记录，不清待核实状态。 */
function retryRejected(message: string): void {
  invalidateEquipment()
  if (unmounted) return
  submitting.value = null
  pendingNote.value = 'unchecked'
  pendingRejection.value = message
  void verifyPending()
}

/** 记录是否已完成：完成时间是非空字符串才算，null 或空白字符串都不按已完成显示。 */
function isCompleted(record: MaintenanceView): boolean {
  return typeof record.resolvedAt === 'string' && record.resolvedAt.trim() !== ''
}

/**
 * 在器械的维修记录里按记录编号查找：先查点按钮时那一页（preferredPage），找不到再从第 1 页起
 * 以每页 100 条逐页翻查，直到找到或翻完；维修记录按报修时间倒序，新报修可能把旧记录挤到后面。
 * 只认形状合法、属于这件器械且编号相同的记录：别的器械的同号记录与形状不完整的命中项都跳过，继续找。
 * 每个请求都带调用方的中止信号，每页开始前先看信号：已中止就不再发请求。total 缺失或不是有限非负整数时
 * 无法判断还有没有下一页：抛错，由调用方按核对失败处理。
 */
async function findMaintenanceRecord(id: EntityId, maintenanceId: EntityId, preferredPage: number, preferredPageSize: number, signal: AbortSignal): Promise<MaintenanceView | null> {
  const matches = (item: unknown): item is MaintenanceView => isMaintenanceView(item) && item.equipmentId === id && item.id === maintenanceId
  const preferred = await api.listMaintenance(id, { page: preferredPage, pageSize: preferredPageSize }, signal)
  const hit = preferred.items.find(matches)
  if (hit) return hit
  const pageSize = 100
  for (let page = 1; ; page += 1) {
    if (signal.aborted) throw new axios.CanceledError()
    const result = await api.listMaintenance(id, { page, pageSize }, signal)
    if (typeof result.total !== 'number' || !Number.isFinite(result.total) || result.total < 0) {
      throw new Error('malformed page total')
    }
    const found = result.items.find(matches)
    if (found) return found
    if (page * pageSize >= result.total) return null
  }
}

/** 核对待核实动作是否已生效：报废按详情状态，完成维修按维修记录是否已有完成时间。 */
async function verifyPending(): Promise<void> {
  const id = equipmentId.value
  const action = pending.value
  if (!id || action === null || busy.value) return
  const mine = ++attempt
  // 中止上一次核对（若有）再新建控制器：换器械与卸载时中止它，翻查不再翻旧器械的页。
  verifyController?.abort()
  const controller = new AbortController()
  verifyController = controller
  verifying.value = true
  if (action.kind === 'retire') {
    try {
      const view = await api.getEquipment(id, controller.signal)
      if (mine !== attempt) {
        invalidateEquipment()
        return
      }
      verifying.value = false
      if (isEquipmentView(view) && view.status === 'retired') {
        // 重新提交被拒后核对到已报废：这次重发没有必要，原报废早已生效，不声称是这次提交成功。
        retiredDone(view, pendingRejection.value !== null ? '这件器械已经报废，无需重复操作。' : undefined)
        return
      }
      pendingNote.value = 'pending'
    } catch (error) {
      if (mine !== attempt) return
      verifying.value = false
      // 核对请求被取消（会话清除或页面离开）：不是核对失败，待核实面板与核对说明保持原样。
      if (axios.isCancel(error) || controller.signal.aborted) return
      pendingNote.value = 'failed'
    }
    return
  }
  // 完成维修：按维修记录是否已有完成时间核对；核对期间不发完成请求，翻完仍找不到按无法核对处理。
  try {
    const record = await findMaintenanceRecord(id, action.maintenanceId, action.page, action.pageSize, controller.signal)
    if (mine !== attempt) {
      invalidateEquipment()
      return
    }
    verifying.value = false
    if (record === null) {
      pendingNote.value = 'unverifiable'
      return
    }
    if (isCompleted(record)) {
      finishDone(record)
      return
    }
    pendingNote.value = 'pending'
  } catch (error) {
    if (mine !== attempt) return
    verifying.value = false
    // 核对请求被取消（会话清除或页面离开）：不是核对失败，待核实面板与核对说明保持原样。
    if (axios.isCancel(error) || controller.signal.aborted) return
    pendingNote.value = 'failed'
  }
}

/** 待核实面板里的「重新提交」：完成维修幂等重发（按成功处理）；报废再发一次，被明确拒绝时只拒绝这次重发，原报废结果仍按核对展示。 */
async function resubmitPending(): Promise<void> {
  const action = pending.value
  if (action === null) return
  const id = equipmentId.value
  if (!id || busy.value) return
  if (action.kind === 'finish') {
    await finish(action.maintenanceId)
    return
  }
  const mine = ++attempt
  submitting.value = 'retire'
  try {
    const view = await api.retireEquipment(id)
    if (mine !== attempt) {
      invalidateEquipment()
      return
    }
    if (!isEquipmentView(view)) {
      enterPendingRetire()
      return
    }
    retiredDone(view)
  } catch (error) {
    // 迟到的失败：不写页面状态；结果未知时结果可能已在服务端生效，让器械查询缓存失效，
    // 明确拒绝与取消照旧直接返回。
    if (mine !== attempt) {
      if (!axios.isCancel(error) && (!(error instanceof ApiError) || isUnknownOutcome(error))) invalidateEquipment()
      return
    }
    submitting.value = null
    // 会话清除（退出、登录失效、切换账号）会中止在途请求：取消不代表结果未知，不进待核实、不发核对。
    if (axios.isCancel(error)) return
    if (!(error instanceof ApiError)) {
      enterPendingRetire()
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        pending.value = { kind: 'retire' }
        pendingNote.value = 'unchecked'
        pendingRejection.value = null
        return
      }
      enterPendingRetire()
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页：不再失效缓存或显示马上被盖掉的提示。
      return
    }
    // 明确拒绝（403 / 404 / 409 / 422）只拒绝这次重发：原来的报废结果仍未知（409 也可能是因为新报修
    // 留下了未完成维修），保留待核实并记下后端原句，立即重新核对；核对到已报废才按已生效展示。
    retryRejected(error.payload.message)
  }
}

function changeMaintenancePage(page: number): void {
  maintenancePage.value = page
}

function changeMaintenancePageSize(pageSize: number): void {
  maintenancePageSize.value = pageSize
  maintenancePage.value = 1
}

// 同一路由记录内手改地址栏直跳其他器械（组件不重挂载）时整体重置：待核实面板、提示条与维修记录分页都不带进新器械。
watch(equipmentId, () => {
  // 代号自增：在途的提交与核实醒来后不再写状态（无在途时自增没有副作用）。
  attempt += 1
  // 中止在途的核对翻查：不再翻旧器械的维修记录页。
  verifyController?.abort()
  confirmingRetire.value = false
  confirmingFinish.value = null
  submitting.value = null
  verifying.value = false
  pending.value = null
  pendingNote.value = 'unchecked'
  pendingRejection.value = null
  noticing.value = null
  maintenancePage.value = 1
})

const maintenanceTitle = useId()
onBeforeUnmount(() => { unmounted = true; attempt += 1; verifyController?.abort() })
</script>
