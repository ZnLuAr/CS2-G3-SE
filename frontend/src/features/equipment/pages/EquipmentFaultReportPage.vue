<template>
  <div class="page">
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

      <!-- 报修成功后的结果面板：核对到已登记时器械已是维修中，面板的显示优先于状态说明块 -->
      <section v-if="result" class="sheet result-block" aria-label="报修结果">
        <NoticeBar variant="ok" title="报修已登记">器械已转为维修中，维修完成前不能再次报修。</NoticeBar>
        <dl class="kv">
          <template v-if="result.record">
            <dt>维修记录编号</dt>
            <dd class="num">{{ result.record.id }}</dd>
            <dt>故障描述</dt>
            <dd>{{ result.record.description }}</dd>
            <dt>报修时间</dt>
            <dd class="num">{{ formatDateTime(result.record.reportedAt) }}</dd>
            <dt>状态</dt>
            <dd>未完成</dd>
          </template>
          <template v-else>
            <dt>故障描述</dt>
            <dd>{{ result.description }}</dd>
            <dt>器械状态</dt>
            <dd>维修中</dd>
          </template>
        </dl>
        <p v-if="!result.record" class="footnote">这次提交的返回没有送达，已按器械当前状态核对为已登记。维修记录编号未取回，可请管理员在器械详情的维修记录中查看。</p>
        <div class="form__actions">
          <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
          <RouterLink class="btn btn-secondary" :to="exitTo">{{ exitLabel }}</RouterLink>
        </div>
      </section>

      <!-- 状态不可报修：不显示表单，说明原因并给返回入口 -->
      <EmptyState v-else-if="data.status !== 'available'" :title="stateTitle" :message="stateMessage">
        <template #actions>
          <RouterLink class="btn btn-primary" :to="backToDetail">返回器械详情</RouterLink>
        </template>
      </EmptyState>

      <form v-else class="sheet form" novalidate aria-label="器械报修" @submit.prevent="submit">
        <NoticeBar v-if="panel" variant="warn" title="报修结果待核实">
          <p>上次提交没有收到明确结果，这条报修可能已经登记。核对只查询器械详情，不会重复提交。</p>
          <p v-if="note === 'notFound'">刚刚核对过，这次报修还没有生效。</p>
          <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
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
            <button type="button" class="btn btn-primary" :disabled="busy" @click="verify">
              {{ phase === 'verifying' ? '正在核对…' : '刷新核对' }}
            </button>
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="resubmit">
              {{ phase === 'submitting' ? '正在提交…' : '重新提交' }}
            </button>
          </template>
          <template v-else>
            <RouterLink class="btn btn-secondary" :to="backToDetail">取消</RouterLink>
            <button type="submit" class="btn btn-primary" :disabled="submitting || conflictLocked">{{ submitting ? '正在提交…' : '提交报修' }}</button>
          </template>
        </div>
        <p v-if="conflictLocked" class="footnote">这件器械当前不能报修。</p>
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
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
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
/**
 * 409 的两种来源按错误类型区分：ConflictError（errorType 为 'ConflictError'）表示已有未完成的维修，
 * 即上次提交其实已生效；InvalidState 表示器械状态不允许报修（如维修中、已报废）。
 * errorType 缺失或取值不明时退回按消息文案匹配的兜底。
 */
const DUPLICATE_FAULT_TYPES = new Set(['ConflictError'])
/** Service 对「已有未完成的维修」的拒绝句；兜底分支按它识别已登记。 */
const DUPLICATE_FAULT_MESSAGE = '这件器械已有未完成的维修，不能重复报修'

/** 报修结果面板：record 为空表示按器械状态核对为已登记、记录编号未取回。 */
interface FaultResult {
  record: MaintenanceView | null
  description: string
}

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按器械状态核对；
 * pending 核对后仍未生效；success 已进入结果面板。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的核对说明：unchecked 还没有核对结果，notFound 核对到尚未生效，failed 核对本身失败。 */
type Note = 'unchecked' | 'notFound' | 'failed'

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
  : '报废的器械不能再提交报修。'))

const description = ref('')
const errors = reactive<EquipmentFormErrors>({})
watch(description, () => { delete errors.description })

const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
/** 是否处于待核实面板：上次提交结果未知，页面只提供核对与按原描述重新提交。 */
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 结果未知时冻结的原描述；重新提交复用这一份。 */
const frozenInput = ref<string | null>(null)
const result = ref<FaultResult | null>(null)
/** 409「当前不能报修」后提交按钮禁用；输入与顶部提示保留。 */
const conflictLocked = ref(false)
/**
 * 提交代号：开始一次提交或核对、换器械、卸载时自增；在途请求醒来后代号不一致就丢弃结果，
 * 不写页面状态（迟到的报修成功只让器械查询缓存失效）。
 */
let attempt = 0
/** 页面已卸载：之后请求才成功时只失效缓存。 */
let unmounted = false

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
  await send(id, normalized.description, mine, false)
}

/** 待核实面板里的「重新提交」：复用冻结的原描述再发一次。 */
async function resubmit(): Promise<void> {
  const id = equipmentId.value
  const input = frozenInput.value
  if (!id || !input || busy.value) return
  const mine = ++attempt
  phase.value = 'submitting'
  await send(id, input, mine, true)
}

async function send(id: EntityId, input: string, mine: number, isResubmit: boolean): Promise<void> {
  let record: MaintenanceView
  try {
    record = await api.reportFault(id, input)
  } catch (error) {
    // 在途期间换器械或卸载：迟到的明确失败与结果未知都不再写页面状态。
    if (mine !== attempt) return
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
      // 「重新提交」遇到「不能重复报修」（后端 ConflictError）说明上次其实已生效：核对状态后按已登记处理，不声称这次提交成功。
      if (isResubmit && (DUPLICATE_FAULT_TYPES.has(error.payload.errorType) || error.payload.message.includes(DUPLICATE_FAULT_MESSAGE))) {
        await verifyAsRegistered(id, mine)
        return
      }
      rejectConflict(error)
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        enterPanel()
        return
      }
      // 结果未知：只按器械状态核对，不再自动发第二次 POST。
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

/** 409「当前不能报修」：显示后端原句，提交禁用、字段下说明；重取详情让顶部状态随之更新。 */
function rejectConflict(error: ApiError): void {
  phase.value = 'form'
  panel.value = false
  formError.value = error.payload.message
  conflictLocked.value = true
  errors.description = '这件器械当前不能报修。'
  invalidateEquipment()
}

function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
}

/** 核对报修是否已登记：器械状态转为维修中即已登记（记录编号未取回）。 */
async function verify(): Promise<void> {
  const id = equipmentId.value
  if (!id || frozenInput.value === null) return
  const mine = ++attempt
  panel.value = true
  phase.value = 'verifying'
  try {
    const view = await api.getEquipment(id)
    if (mine !== attempt) {
      // 迟到的核对结果：只失效缓存，不写页面状态。
      invalidateEquipment()
      return
    }
    if (isEquipmentView(view) && view.status === 'maintenance') {
      confirmedNoRecord(frozenInput.value)
      return
    }
    phase.value = 'pending'
    note.value = 'notFound'
  } catch {
    if (mine !== attempt) return
    phase.value = 'pending'
    note.value = 'failed'
  }
}

/** 409 后按状态核对为已登记（「重新提交」路径共用）。 */
async function verifyAsRegistered(id: EntityId, mine: number): Promise<void> {
  panel.value = true
  phase.value = 'verifying'
  try {
    const view = await api.getEquipment(id)
    if (mine !== attempt) {
      invalidateEquipment()
      return
    }
    const input = frozenInput.value ?? ''
    if (isEquipmentView(view) && view.status === 'maintenance') confirmedNoRecord(input)
    else {
      phase.value = 'pending'
      note.value = 'notFound'
    }
  } catch {
    if (mine !== attempt) return
    phase.value = 'pending'
    note.value = 'failed'
  }
}

/** 报修成功（提交返回维修记录）：失效缓存并进入结果面板。 */
function confirmedRecord(record: MaintenanceView): void {
  invalidateEquipment()
  if (unmounted) return
  clearErrors()
  result.value = { record, description: record.description }
  phase.value = 'success'
  panel.value = false
  note.value = 'unchecked'
}

/** 核对为已登记但记录编号未取回：进无编号结果面板。 */
function confirmedNoRecord(description: string): void {
  invalidateEquipment()
  if (unmounted) return
  clearErrors()
  result.value = { record: null, description }
  phase.value = 'success'
  panel.value = false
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
  panel.value = false
  note.value = 'unchecked'
  frozenInput.value = null
  result.value = null
  phase.value = 'form'
})

onBeforeUnmount(() => { unmounted = true; attempt += 1 })
</script>
