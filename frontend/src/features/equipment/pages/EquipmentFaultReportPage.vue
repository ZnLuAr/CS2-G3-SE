<template>
  <div class="page fault-page">
    <!-- 「没有找到这件器械」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="backToDetail">返回器械详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这件器械" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exitTo">{{ exitLabel }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载器械资料…" />
    <ErrorState
      v-else-if="isError && !data"
      title="器械资料加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留目标器械与表单，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="器械资料刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />

      <!-- 顶部显示要报修的器械：状态、名称与资产编号 -->
      <section class="sheet fault-target" aria-label="报修对象">
        <EquipmentStatusBadge :status="data.status" />
        <p class="fault-target__name">{{ data.name }}</p>
        <p class="fault-target__meta">资产编号 <span class="num">{{ data.assetCode }}</span></p>
      </section>

      <!-- 报修成功后的结果面板：只有服务端返回了维修记录才进入，优先于状态说明块显示 -->
      <section v-if="result" class="sheet result-block" aria-label="报修结果">
        <NoticeBar variant="ok" title="报修已登记">器械已转为维修中，维修完成前不能再次报修。</NoticeBar>
        <dl class="kv">
          <dt>维修记录编号</dt>
          <dd class="num">{{ result.record.id }}</dd>
          <dt>故障描述</dt>
          <dd>{{ result.record.description }}</dd>
          <dt>报修时间</dt>
          <dd class="num">{{ formatDateTime(result.record.reportedAt) }}</dd>
          <dt>状态</dt>
          <dd>未完成</dd>
        </dl>
        <div class="form__actions">
          <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
          <RouterLink class="btn btn-secondary" :to="exitTo">{{ exitLabel }}</RouterLink>
        </div>
      </section>

      <!-- 状态不可报修：不显示表单，说明原因并给返回入口（待核实面板在表单里，核对期间面板优先；
           409 被拒后的锁定期间同样保留表单，后端的拒绝说明与已填的描述都在表单里） -->
      <EmptyState v-else-if="data.status !== 'available' && !panel && !conflictLocked" :title="stateTitle" :message="stateMessage">
        <template #actions>
          <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
        </template>
      </EmptyState>

      <form v-else class="sheet form" novalidate aria-label="器械报修" @submit.prevent="submit">
        <NoticeBar v-if="panel" variant="warn" title="报修结果未确认">
          <p>上次提交没有收到明确结果，这条报修是否登记无法确认。核对只查询器械状态，不会重复提交。</p>
          <!-- 核对进行中只显示这一句：上一次的结论或失败说明等这次请求结束后再换 -->
          <p v-if="phase === 'verifying'">正在查询器械当前状态…</p>
          <p v-else-if="note === 'status' && data?.status === 'maintenance'">器械当前状态：维修中。这件器械已有未完成的报修，但不能确认是这一次提交，请管理员在器械详情的维修记录中核对。</p>
          <p v-else-if="note === 'status' && data?.status === 'available'">器械当前状态：可用。如果刚才的报修已登记，维修也已经完成；需要报修请发起新报修。</p>
          <p v-else-if="note === 'status' && data?.status === 'retired'">器械当前状态：已报废。不能再报修，如有需要请联系前台。</p>
          <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
          <p v-else>点“刷新状态”查询器械当前状态。</p>
        </NoticeBar>
        <NoticeBar v-else-if="formError" variant="err">
          <p>{{ formError }}</p>
          <template v-if="conflictLocked" #actions>
            <RouterLink class="btn btn-secondary" :to="backToDetail">查看器械详情</RouterLink>
          </template>
        </NoticeBar>

        <p class="form__legend">带 * 的为必填项</p>
        <FormField id="equipment-description" label="故障描述" required :hint="panel ? FROZEN_HINT : '1～1000 个字符，写明故障现象，方便维修人员定位。'" :error="errors.description">
          <template #default="{ id, invalid, required, describedby }">
            <textarea
              :id="id"
              v-model="description"
              class="input input--area"
              name="description"
              autocomplete="off"
              :readonly="frozen"
              :aria-invalid="invalid"
              :aria-required="required"
              :aria-describedby="describedby"
            />
          </template>
        </FormField>

        <div class="form__actions">
          <template v-if="panel">
            <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
            <button type="button" class="btn btn-secondary" :disabled="busy || refreshing" @click="verify">
              {{ phase === 'verifying' ? '正在核对…' : '刷新状态' }}
            </button>
            <!-- 「发起新报修」先重取详情，成功且器械仍可用才打开确认框；重取期间显示「正在刷新…」 -->
            <button v-if="note === 'status' && data?.status === 'available'" type="button" class="btn btn-secondary" :disabled="busy || refreshing" @click="openNewFaultConfirm">
              {{ refreshing ? '正在刷新…' : '发起新报修' }}
            </button>
          </template>
          <template v-else>
            <RouterLink class="btn btn-secondary" :to="backToDetail">取消</RouterLink>
            <button type="submit" class="btn btn-primary" :disabled="submitting || conflictLocked">{{ submitting ? '正在提交…' : '提交报修' }}</button>
          </template>
        </div>
      </form>
    </template>

    <ConfirmDialog
      v-if="leave.confirming.value"
      v-model:open="leave.confirming.value"
      title="放弃已填写的内容？"
      :message="leave.message"
      confirm-label="放弃"
      cancel-label="继续填写"
      danger
      @confirm="leave.resolveLeave(true)"
    />
    <!-- 「发起新报修」是显式的新提交：先说明后果，确认后表单才恢复可编辑 -->
    <ConfirmDialog
      v-if="confirmingNewFault"
      v-model:open="confirmingNewFault"
      title="作为新报修再提交？"
      message="上一次提交的结果未确认。继续后描述保留、可以修改，按「提交报修」会登记一条新的报修。"
      confirm-label="继续填写"
      cancel-label="返回核对"
      @confirm="startNewFault"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import axios from 'axios'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import FormField from '../../../shared/components/FormField.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { isEquipmentView, isMaintenanceView, useEquipmentApi, type MaintenanceView } from '../api'
import { equipmentDetailPath } from '../listQuery'
import { normalizeDescription, type EquipmentFormErrors } from '../validation'
import { useLeaveGuard } from '../leaveGuard'
import EquipmentStatusBadge from '../components/EquipmentStatusBadge.vue'

const FROZEN_HINT = '核实期间这项不能修改。'

/** 报修结果面板：只有服务端返回了维修记录（POST 2xx 且形状合法）才进入。 */
interface FaultResult {
  record: MaintenanceView
}

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按器械状态核对；
 * pending 核对后仍未生效；success 已进入结果面板。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的核对说明：unchecked 还没有核对结果，status 核对到器械当前状态，failed 核对本身失败。 */
type Note = 'unchecked' | 'status' | 'failed'

const api = useEquipmentApi()
const queryClient = useQueryClient()
const route = useRoute()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const isAdmin = auth.actor?.role === 'admin'
/** 返回入口：管理员从器械管理进来，其他角色从器械列表进来。 */
const exitTo = isAdmin ? '/admin/equipment' : '/equipment'
const exitLabel = isAdmin ? '返回器械管理' : '返回器械列表'

/** 要报修的器械编号：路由参数不合法时不发请求，页面按「没有找到这件器械」处理。 */
const equipmentId = computed<EntityId | undefined>(() => {
  const param = route.params.equipmentId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// 详情查询键与详情页一致：这里报修成功后失效的缓存能让详情页直接反映维修中。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['equipment', owner, 'detail', equipmentId],
  queryFn: ({ queryKey, signal }) => api.getEquipment(queryKey[3] as EntityId, signal),
  enabled: computed(() => equipmentId.value !== undefined),
})

/** 详情查询的 404 与提交期间的 404 共用这一展示。 */
const saveNotFound = ref(false)
const notFound = computed(() => equipmentId.value === undefined || saveNotFound.value
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

const notFoundMessage = computed(() => {
  if (equipmentId.value !== undefined) return '这件器械的档案不存在，请从器械列表重新进入。'
  return '器械编号应是不以 0 开头的正整数，请从器械列表重新进入。'
})

const backToDetail = computed(() => (equipmentId.value ? equipmentDetailPath(equipmentId.value) : exitTo))

const stateTitle = computed(() => (data.value?.status === 'maintenance' ? '这件器械正在维修' : '已报废的器械不能报修'))
const stateMessage = computed(() => (data.value?.status === 'maintenance'
  ? '已有未完成的维修记录，完成后再报修。'
  : '这件器械已报废，不能再报修。如有需要请联系前台。'))

const description = ref('')
const errors = reactive<EquipmentFormErrors>({})
watch(description, () => { delete errors.description })

const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 是否处于待核实面板：上次提交结果未知，页面只读器械状态核对，不再对同一次提交重发。 */
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 结果未知时记下的本次提交描述，核对路径以它为前提；「发起新报修」确认后清空。 */
const frozenInput = ref<string | null>(null)
const result = ref<FaultResult | null>(null)
/** 409「当前不能报修」后提交按钮禁用；输入与顶部提示保留。详情重新读到器械恢复可用时解除（见下方监听）。 */
const conflictLocked = ref(false)
/** 「发起新报修」的确认对话框是否打开。 */
const confirmingNewFault = ref(false)
/** 点「发起新报修」后正在重取详情：期间该按钮显示「正在刷新…」并禁用，「刷新状态」也禁用。 */
const refreshing = ref(false)
/**
 * 提交代号：开始一次提交或核对、换器械、卸载时自增；在途请求醒来后代号不一致就丢弃结果，
 * 不写页面状态（迟到的报修成功只让器械查询缓存失效）。
 */
let attempt = 0
/** 页面已卸载：之后请求才成功时只失效缓存。 */
let unmounted = false

// 409 被拒后的锁定期间，详情重新读到的状态决定锁定是否继续：器械恢复可用（如维修完成）时解除锁定并清掉
// 拒绝说明，可以重新提交；读到其他状态保持锁定。
watch(() => data.value?.status, (status) => {
  if (!conflictLocked.value || status !== 'available') return
  conflictLocked.value = false
  formError.value = null
})

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')
const frozen = computed(() => panel.value || submitting.value)
/** 描述有未提交的内容且处于可编辑态时，离开页面要先确认；待核实与提交中直接离开。 */
const dirty = computed(() => !panel.value && phase.value === 'form' && description.value.trim() !== '')
const leave = useLeaveGuard(dirty, '故障描述还没有提交，返回后需要重新填写。')

/** 让当前账号名下的器械查询缓存（列表、详情、维修记录）全部失效。 */
function invalidateEquipment(): void {
  void queryClient.invalidateQueries({ queryKey: ['equipment', owner] })
}

function clearErrors(): void {
  delete errors.description
  formError.value = null
}

async function submit(): Promise<void> {
  const id = equipmentId.value
  if (!id || busy.value || conflictLocked.value) return
  clearErrors()
  const normalized = normalizeDescription(description.value)
  // 前端校验不通过时不发请求。
  if (!normalized.description) {
    Object.assign(errors, normalized.errors)
    return
  }
  const mine = ++attempt
  frozenInput.value = normalized.description
  phase.value = 'submitting'
  await send(id, normalized.description, mine)
}

async function send(id: EntityId, input: string, mine: number): Promise<void> {
  let record: MaintenanceView
  try {
    record = await api.reportFault(id, input)
  } catch (error) {
    // 在途期间换器械或卸载：迟到的明确失败与结果未知都不再写页面状态。
    if (mine !== attempt) return
    // 请求被取消（会话清除时客户端中止旧请求）：这次请求没有结果，不算结果未知，
    // 页面回到可提交状态，不进待核实面板、不发核对请求。
    if (axios.isCancel(error)) {
      phase.value = 'form'
      return
    }
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (error.status === 404) {
      // 提交期间器械被删除：详情查询键对应的缓存里还是旧状态，翻本地标志按「没有找到这件器械」处理。
      phase.value = 'form'
      panel.value = false
      saveNotFound.value = true
      return
    }
    if (error.status === 409) {
      // 首次提交被明确拒绝：409 只说明服务端现有未完成的维修或状态不允许，不说明这次提交已登记。
      rejectConflict(error)
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        // 服务要求先退出：全局退出处理器已取消请求并开始跳转，页面不再发请求，只进入待核实面板。
        enterPanel()
        return
      }
      // 结果未知：只按器械状态核对，不对同一次提交发第二次 POST。
      await verify()
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页。
      return
    }
    rejected(error)
    return
  }
  if (mine !== attempt) {
    // 迟到的成功：结果仍算数，失效缓存；不再写页面状态。
    invalidateEquipment()
    return
  }
  // 2xx 但响应体不是维修记录（空串、null 等）：结果按未知处理，停在待核实面板。
  if (!isMaintenanceView(record) || record.equipmentId !== id) {
    enterPanel()
    return
  }
  confirmedRecord(record)
}

/** 明确被拒绝（422）：描述恢复可编辑，保留已填内容。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  panel.value = false
  const fields = error.status === 422 ? (error.payload.fields ?? []) : []
  if (fields.length === 0 || fields.includes('description')) errors.description = error.payload.message
  else formError.value = error.payload.message
}

/** 409「当前不能报修」：提示条里已有后端原句与「查看器械详情」，同一句结论不再在字段下与脚注重复。 */
function rejectConflict(error: ApiError): void {
  phase.value = 'form'
  panel.value = false
  formError.value = error.payload.message
  conflictLocked.value = true
  invalidateEquipment()
}

function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
}

/**
 * 结果未知后的核对：只读器械详情；器械状态与本次提交没有绑定关系，不能据此判「已登记」。
 * 核对到的视图写回详情缓存（键与详情查询一致），面板的状态结论与「发起新报修」按钮读这份缓存
 * 里的当前状态，顶部「报修对象」徽标随之更新。
 * 发请求前记下详情缓存的引用（查询库对内容相同的结果保留原引用）：核对期间缓存被别的查询写过时
 * （如同一键的后台重取取回了更新的状态），核对取回的视图可能更旧，不写入，等详情查询重新读取完成后
 * 再按读到的状态下结论（见 rereadThenConclude）。
 * 核对期间另有一个详情读取在途时，这个读取取数可能早于这次核对：写入核实视图之前先取消它，等取消结束后
 * 再查一次代号归属与缓存引用；不取消的话，它迟到后会把刚写入的核实视图盖回旧状态，面板结论与徽标跟着回旧值。
 */
async function verify(): Promise<void> {
  const id = equipmentId.value
  if (!id || frozenInput.value === null) return
  const mine = ++attempt
  const detailKey = ['equipment', owner, 'detail', id] as const
  const cachedBefore = queryClient.getQueryData(detailKey)
  panel.value = true
  phase.value = 'verifying'
  try {
    const view = await api.getEquipment(id)
    if (mine !== attempt) {
      // 迟到的核对结果：只失效缓存，不写页面状态。
      invalidateEquipment()
      return
    }
    if (!isEquipmentView(view)) {
      // 核对拿到的视图形状不合法：与查询失败同样处理。
      phase.value = 'pending'
      note.value = 'failed'
      return
    }
    if (queryClient.getQueryData(detailKey) !== cachedBefore) {
      // 缓存被别的查询写过：核对取回的视图可能更旧，不写入；等详情查询重新读取完成后再下结论。
      await rereadThenConclude(mine)
      return
    }
    // 写入之前先取消在途的详情读取（如窗口重新聚焦触发的后台重取）：它取数可能早于这次核对，迟到后会把
    // 刚写入的核实视图盖回旧值，待核实面板的结论与「报修对象」徽标跟着回到旧状态。
    await queryClient.cancelQueries({ queryKey: detailKey, exact: true })
    // 等待取消期间页面可能已换器械或卸载：核实结果只让器械查询失效，不写缓存与页面状态。
    if (mine !== attempt) {
      invalidateEquipment()
      return
    }
    if (queryClient.getQueryData(detailKey) !== cachedBefore) {
      // 等待期间缓存又被别的查询写过：同样不写入，等详情查询重新读取完成后再下结论。
      await rereadThenConclude(mine)
      return
    }
    queryClient.setQueryData(detailKey, view)
    phase.value = 'pending'
    note.value = 'status'
  } catch (error) {
    if (mine !== attempt) return
    phase.value = 'pending'
    // 核对请求被取消（会话清除时客户端中止旧请求）：不算核对失败，待核实面板保留、核对说明不变。
    if (!axios.isCancel(error)) note.value = 'failed'
  }
}

/**
 * 核对期间详情缓存被别的查询写过：核对取回的视图可能更旧，不写入；让详情查询重新读取，读取期间保持核对中，
 * 读到结果后按缓存里的当前状态下结论。重新读取失败时缓存里的状态可能已经过期（如后台读取带回的是提交之前的
 * 「可用」，而核对读到的是「维修中」），不给状态结论、不提供「发起新报修」，只说明暂时无法查询。
 */
async function rereadThenConclude(mine: number): Promise<void> {
  const reread = await refetch()
  if (mine !== attempt) return
  phase.value = 'pending'
  if (reread.isError || !isEquipmentView(reread.data)) {
    note.value = 'failed'
    return
  }
  note.value = 'status'
}

/** 报修成功（提交返回维修记录）：失效缓存并进入结果面板。 */
function confirmedRecord(record: MaintenanceView): void {
  invalidateEquipment()
  if (unmounted) return
  clearErrors()
  result.value = { record }
  phase.value = 'success'
  panel.value = false
  note.value = 'unchecked'
}

/**
 * 「发起新报修」：先重取详情，重取成功且器械仍是可用才打开确认框（先刷新、后开框）。重取失败时不开框、
 * 保留未确认结果面板，原因由页面上方既有的「器械资料刷新失败」提示给出；重取到不可报修的状态时也不开框，
 * 面板的结论句随缓存状态更新，「发起新报修」按钮按现有条件不再显示。
 * 代号在重取开始时自增：在途期间换器械或卸载后，迟到的重取结果不再开框。
 */
async function openNewFaultConfirm(): Promise<void> {
  const id = equipmentId.value
  if (!id || busy.value || refreshing.value || data.value?.status !== 'available') return
  const mine = ++attempt
  refreshing.value = true
  try {
    const reread = await refetch()
    if (mine !== attempt) return
    if (reread.isError || data.value?.status !== 'available') return
    confirmingNewFault.value = true
  } finally {
    if (mine === attempt) refreshing.value = false
  }
}

/**
 * 「发起新报修」确认后：回到可编辑表单，描述保留，再按「提交报修」登记的是一条新报修。
 * 确认时器械已经不能报修（确认框开着期间状态又变了）：面板保留，不恢复表单。
 */
function startNewFault(): void {
  confirmingNewFault.value = false
  if (data.value?.status !== 'available') return
  panel.value = false
  phase.value = 'form'
  frozenInput.value = null
  note.value = 'unchecked'
}

// 同一路由记录内手改地址栏直跳其他器械（组件不重挂载）时整体重置：描述、待核实面板与结果面板都不带进新器械。
watch(equipmentId, () => {
  // 代号自增：在途的提交与核对醒来后不再写状态（无在途时自增没有副作用）。
  attempt += 1
  description.value = ''
  clearErrors()
  saveNotFound.value = false
  conflictLocked.value = false
  confirmingNewFault.value = false
  refreshing.value = false
  panel.value = false
  note.value = 'unchecked'
  frozenInput.value = null
  result.value = null
  phase.value = 'form'
})

onBeforeUnmount(() => { unmounted = true; attempt += 1 })
</script>
