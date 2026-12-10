<template>
  <div class="page fault-page">
    <!-- 「没有找到这件器械」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="backToDetail">返回器械详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这件器械" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exitTo">{{ exitLabel }}</RouterLink>
      </template>
    </ErrorState>
    <!-- 核实只按请求编号查询，不依赖器械详情：结果面板与待核实面板都照常显示，详情读不到时在上方补失败提示 -->
    <template v-else-if="result">
      <ErrorState
        v-if="isError"
        :title="data ? '器械资料刷新失败' : '器械资料加载失败'"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <section v-if="data" class="sheet fault-target" aria-label="报修对象">
        <EquipmentStatusBadge :status="data.status" />
        <p class="fault-target__name">{{ data.name }}</p>
        <p class="fault-target__meta">资产编号 <span class="num">{{ data.assetCode }}</span></p>
      </section>
      <section class="sheet result-block" aria-label="报修结果">
        <NoticeBar variant="ok" title="报修已登记">
          {{ result.resolvedAt === null ? '器械已转为维修中，维修完成前不能再次报修。' : '这条维修记录已经完成。' }}
        </NoticeBar>
        <dl class="kv">
          <dt>维修记录编号</dt>
          <dd class="num">{{ result.id }}</dd>
          <dt>故障描述</dt>
          <dd>{{ result.description }}</dd>
          <dt>报修时间</dt>
          <dd class="num">{{ formatDateTime(result.reportedAt) }}</dd>
          <dt>状态</dt>
          <dd>{{ result.resolvedAt === null ? '未完成' : '已完成' }}</dd>
        </dl>
        <div class="form__actions">
          <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
          <RouterLink class="btn btn-secondary" :to="exitTo">{{ exitLabel }}</RouterLink>
        </div>
      </section>
    </template>

    <template v-else-if="panel">
      <ErrorState
        v-if="isError"
        :title="data ? '器械资料刷新失败' : '器械资料加载失败'"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <section v-if="data" class="sheet fault-target" aria-label="报修对象">
        <EquipmentStatusBadge :status="data.status" />
        <p class="fault-target__name">{{ data.name }}</p>
        <p class="fault-target__meta">资产编号 <span class="num">{{ data.assetCode }}</span></p>
      </section>
      <form class="sheet form" novalidate aria-label="器械报修" @submit.prevent="submit">
        <NoticeBar variant="warn" title="报修结果未确认">
          <!-- 核实或按原内容重试进行中只显示对应的一句：上一次的结论或失败说明等这次请求结束后再换 -->
          <p v-if="phase === 'verifying'">正在按请求编号查询报修结果…</p>
          <p v-else-if="phase === 'submitting'">正在按原内容重新提交：使用同一个请求编号，服务端已登记时返回原记录，不会重复报修。</p>
          <template v-else>
            <p>上次提交没有收到明确结果，正在按请求编号核实；核实只查询，不会重复提交。</p>
            <p v-if="note === 'notFound'">暂时查不到这次报修的结果，服务端可能还没有收到这次提交。可以稍后再查，或按原内容重试：重试用同一个请求编号，服务端已登记时返回原记录，不会重复报修。</p>
            <p v-else-if="note === 'rejected'">按原内容重试被拒绝：{{ rejection }}。最初那次提交的结果仍待核实，可以稍后再查一次。</p>
            <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
          </template>
        </NoticeBar>

        <p class="form__legend">带 * 的为必填项</p>
        <FormField id="equipment-description" label="故障描述" required :hint="FROZEN_HINT" :error="errors.description">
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
          <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
          <button type="button" class="btn btn-secondary" :disabled="busy" @click="verify">
            {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
          </button>
          <button v-if="note !== 'rejected'" type="button" class="btn btn-secondary" :disabled="busy" @click="retry">
            {{ phase === 'submitting' ? '正在提交…' : '按原内容重试' }}
          </button>
        </div>
      </form>
    </template>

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

      <!-- 状态不可报修：不显示表单，说明原因并给返回入口（接管了待核实记录时面板优先；
           409 被拒后的锁定期间同样保留表单，后端的拒绝说明与已填的描述都在表单里） -->
      <EmptyState v-if="data.status !== 'available' && !conflictLocked" :title="stateTitle" :message="stateMessage">
        <template #actions>
          <RouterLink class="btn btn-primary" :to="backToDetail">查看器械详情</RouterLink>
        </template>
      </EmptyState>

      <form v-else class="sheet form" novalidate aria-label="器械报修" @submit.prevent="submit">
        <NoticeBar v-if="panel" variant="warn" title="报修结果未确认">
          <!-- 核实或按原内容重试进行中只显示对应的一句：上一次的结论或失败说明等这次请求结束后再换 -->
          <p v-if="phase === 'verifying'">正在按请求编号查询报修结果…</p>
          <p v-else-if="phase === 'submitting'">正在按原内容重新提交：使用同一个请求编号，服务端已登记时返回原记录，不会重复报修。</p>
          <template v-else>
            <p>上次提交没有收到明确结果，正在按请求编号核实；核实只查询，不会重复提交。</p>
            <p v-if="note === 'notFound'">暂时查不到这次报修的结果，服务端可能还没有收到这次提交。可以稍后再查，或按原内容重试：重试用同一个请求编号，服务端已登记时返回原记录，不会重复报修。</p>
            <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
          </template>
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
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="verify">
              {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
            </button>
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="retry">
              {{ phase === 'submitting' ? '正在提交…' : '按原内容重试' }}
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
import type { PendingCommand } from '../../../shared/pendingCommands'
import { newRequestId } from '../../../shared/requests'
import { isMaintenanceView, useEquipmentApi, type MaintenanceView } from '../api'
import { equipmentDetailPath } from '../listQuery'
import { isFaultReportInput, normalizeDescription, type EquipmentFormErrors, type FaultReportInput } from '../validation'
import { useBeforeUnloadGuard } from '../beforeUnloadGuard'
import { useLeaveGuard } from '../../../shared/leaveGuard'
import EquipmentStatusBadge from '../components/EquipmentStatusBadge.vue'

const FROZEN_HINT = '核实期间这项不能修改。'
const STORAGE_ERROR = '浏览器存储不可用，无法记录本次报修的请求编号。请允许本站使用站点存储后刷新页面再试。'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按请求编号查询；
 * pending 查询后仍无结果，等用户再查或按原内容重试；success 已进入结果面板。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的查询说明：unchecked 还没有查询结果，notFound 查不到这次报修，failed 查询本身失败，rejected 按原内容重试被明确拒绝。 */
type Note = 'unchecked' | 'notFound' | 'failed' | 'rejected'

const api = useEquipmentApi()
const queryClient = useQueryClient()
const route = useRoute()
const { auth, pendingCommands } = useAppContext()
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
/** 是否处于待核实面板：上次提交结果未知（或刷新后恢复了记录），页面只提供按编号查询与按原内容重试。 */
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 按原内容重试被明确拒绝时后端返回的原句；只在 rejected 说明期间显示，核实后清空。 */
const rejection = ref<string | null>(null)
/** 接管的待核实记录：核实与按原内容重试都复用它的请求编号与输入。 */
const record = ref<PendingCommand<FaultReportInput> | null>(null)
/** 结果面板里的维修记录：提交成功、重试回放或核实查到时写入，resolvedAt 非空说明维修已完成。 */
const result = ref<MaintenanceView | null>(null)
/** 409「当前不能报修」后提交按钮禁用；输入与顶部提示保留。详情重新读到器械恢复可用时解除（见下方监听）。 */
const conflictLocked = ref(false)
/**
 * 提交代号：开始一次提交或核实、换器械、卸载时自增；在途请求醒来后代号不一致就丢弃结果，
 * 不写页面状态（迟到的报修成功只让器械查询缓存失效）。
 */
let attempt = 0
/** 页面已卸载：之后请求才成功时只失效缓存，记录保留给下次进入本页时核实。 */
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
/** 有待核实记录或正在提交时，描述冻结为原值，保证重试与首次提交用的是同一份输入。 */
const frozen = computed(() => record.value !== null || submitting.value)
/** 描述有未提交的内容且处于可编辑态时，离开页面要先确认；待核实与提交中直接离开。 */
const dirty = computed(() => record.value === null && phase.value === 'form' && description.value.trim() !== '')
const leave = useLeaveGuard(dirty, '故障描述还没有提交，返回后需要重新填写。')
// 填了内容后整页刷新或关闭标签页同样先确认（待核实与结果态不拦），确认框由浏览器显示。
useBeforeUnloadGuard(dirty)

/** 让当前账号名下的器械查询缓存（列表、详情、维修记录）全部失效。 */
function invalidateEquipment(): void {
  void queryClient.invalidateQueries({ queryKey: ['equipment', owner] })
}

function clearErrors(): void {
  delete errors.description
  formError.value = null
}

/** 本账号名下属于某件器械的最旧一条报修待核实记录；别的器械的记录不归本页处理（横幅指向它自己的报修页）。 */
function findStoredFor(id: EntityId): PendingCommand | undefined {
  return pendingCommands.listFor(owner).find(
    item => item.operation === 'report_fault' && isFaultReportInput(item.input) && item.input.equipmentId === id)
}

/** 接管一条待核实记录：描述回填为记录里冻结的原值。 */
function adopt(command: PendingCommand): boolean {
  if (!isFaultReportInput(command.input)) return false
  record.value = { ...command, input: command.input }
  description.value = command.input.description
  return true
}

async function submit(): Promise<void> {
  const id = equipmentId.value
  if (!id || busy.value || record.value || conflictLocked.value) return
  // 存储里已有本账号本器械的待核实记录（如上一次提交在途时被取消）：接管它并转入待核实面板核实，不生成新编号。
  const stored = findStoredFor(id)
  if (stored && adopt(stored)) {
    clearErrors()
    void verify()
    return
  }
  clearErrors()
  const normalized = normalizeDescription(description.value)
  // 前端校验不通过时不生成请求编号，也不发请求。
  if (!normalized.description) {
    Object.assign(errors, normalized.errors)
    return
  }
  const command: PendingCommand<FaultReportInput> = {
    requestId: newRequestId(),
    operation: 'report_fault',
    input: { equipmentId: id, description: normalized.description },
    savedAt: new Date().toISOString(),
  }
  // 先存记录再发请求：存不下来就不发，避免结果未知时没有编号可查。
  try {
    pendingCommands.save(owner, command)
  } catch {
    formError.value = STORAGE_ERROR
    return
  }
  record.value = command
  phase.value = 'submitting'
  await send(command, false)
}

/** 「按原内容重试」：复用记录里的请求编号与输入再发一次提交，服务端已登记时回放原维修记录。 */
async function retry(): Promise<void> {
  const command = record.value
  if (!command || busy.value) return
  phase.value = 'submitting'
  await send(command, true)
}

async function send(command: PendingCommand<FaultReportInput>, retried: boolean): Promise<void> {
  const mine = ++attempt
  let maintenance: MaintenanceView
  try {
    maintenance = await api.reportFault(command.input.equipmentId, command.input.description, command.requestId)
  } catch (error) {
    // 在途期间换器械或卸载：迟到的明确失败与结果未知都不再写页面状态。
    if (mine !== attempt) return
    // 请求被取消（会话清除时客户端中止旧请求）：这次请求没有结果，不算结果未知，
    // 页面回到表单，从待核实面板发起的重试也把面板收起（记录为空时面板里的按钮都没有反应）；
    // 已保存的记录保留，下次提交时接管它再核实。
    if (axios.isCancel(error)) {
      phase.value = 'form'
      record.value = null
      panel.value = false
      return
    }
    // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理：记录保留，停在待核实面板。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (error.status === 404) {
      // 提交期间器械被删除：详情查询键对应的缓存里还是旧状态，翻本地标志按「没有找到这件器械」处理。
      forgetRecord()
      phase.value = 'form'
      panel.value = false
      saveNotFound.value = true
      return
    }
    if (error.status === 409) {
      // 首次提交被明确拒绝：409 只说明服务端现有未完成的维修或状态不允许，不说明这次提交已登记。
      if (!retried) {
        forgetRecord()
        rejectConflict(error)
        return
      }
      // 按原内容重试被拒只拒绝这一次重发：最初那次提交的结果仍待核实，记录与编号必须保留，
      // 否则它之后登记成功时就失去核实入口；器械状态已经变了，让缓存失效。
      retryRejected(error)
      return
    }
    if (isUnknownOutcome(error)) {
      // 结果未知：记录保留，只按编号查询，不对同一次提交发第二次 POST。exit 时全局已跳到服务不可用页，记录留给下次进入再核实。
      if (error.payload.action === 'exit') {
        enterPanel()
        return
      }
      enterPanel()
      await verify()
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页，记录留给原账号重新登录后核实。
      enterPanel()
      return
    }
    forgetRecord()
    rejected(error)
    return
  }
  if (mine !== attempt) {
    // 迟到的成功：结果仍算数，失效缓存；记录保留，下次进入本页时按编号核实后进结果面板。
    invalidateEquipment()
    return
  }
  // 2xx 但响应体不是维修记录（空串、null 等），或器械编号与提交对不上：结果按未知处理，进待核实面板并核实一次。
  if (!isMaintenanceView(maintenance) || maintenance.equipmentId !== command.input.equipmentId) {
    enterPanel()
    await verify()
    return
  }
  confirmedRecord(maintenance)
}

/** 明确被拒绝（422）：记录清除，描述恢复可编辑，保留已填内容。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  panel.value = false
  const fields = error.status === 422 ? (error.payload.fields ?? []) : []
  if (fields.length === 0 || fields.includes('description')) errors.description = error.payload.message
  else formError.value = error.payload.message
}

/** 409「当前不能报修」：记录清除，提示条里显示后端原句与「查看器械详情」，锁定提交，输入保留。 */
function rejectConflict(error: ApiError): void {
  phase.value = 'form'
  panel.value = false
  formError.value = error.payload.message
  conflictLocked.value = true
  invalidateEquipment()
}

/** 按原内容重试被 409 拒绝：保留待核实记录，面板里显示拒绝原句并收起重试入口，等用户再查一次。 */
function retryRejected(error: ApiError): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'rejected'
  rejection.value = error.payload.message
  invalidateEquipment()
}

/** 进入待核实面板：停留在这里等用户再查或按原内容重试。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  showNote('unchecked')
}

/** 切换待核实面板的查询说明：换了说明就不再显示上一次重试被拒的原句。 */
function showNote(value: Note): void {
  note.value = value
  rejection.value = null
}

/**
 * 按请求编号查询报修结果；结果未知后的自动核实与面板里的「再查一次」都走这里，只发这一个查询。
 */
async function verify(): Promise<void> {
  const command = record.value
  if (!command) return
  const mine = ++attempt
  panel.value = true
  phase.value = 'verifying'
  try {
    const found = await api.getFaultReportByRequest(command.requestId)
    if (mine !== attempt) {
      // 迟到的核实成功：只失效缓存，不写页面状态，记录保留给下次进入本页时核实。
      invalidateEquipment()
      return
    }
    // 2xx 但响应体不是维修记录，或器械编号与记录对不上：这次查询不算数，按查询失败处理，记录保留。
    if (!isMaintenanceView(found) || found.equipmentId !== command.input.equipmentId) {
      phase.value = 'pending'
      showNote('failed')
      return
    }
    confirmedRecord(found)
  } catch (error) {
    // 迟到的失败不写页面状态。
    if (mine !== attempt) return
    // 核实请求被取消（会话清除时客户端中止旧请求）：不算核实失败，待核实面板保留、说明不变。
    if (axios.isCancel(error)) {
      phase.value = 'pending'
      return
    }
    if (error instanceof ApiError && error.status === 404) {
      // 查不到这次提交：服务端可能还没有收到，记录保留，可再查或按原内容重试。
      phase.value = 'pending'
      showNote('notFound')
      return
    }
    if (error instanceof ApiError && error.status === 409) {
      // 编号已无法按原样核实：清掉记录回到表单，描述保留，表单顶部显示后端原句。
      forgetRecord()
      panel.value = false
      phase.value = 'form'
      formError.value = error.payload.message
      return
    }
    if (error instanceof ApiError && error.status === 401) {
      // 401 由全局处理器回登录页，记录留给原账号重新登录后核实；面板回到等待状态，不停在「正在查询」。
      phase.value = 'pending'
      return
    }
    // 其余失败（网络、5xx、403，含意料之外的非 ApiError 异常）：记录保留，面板说明暂时无法查询。
    phase.value = 'pending'
    showNote('failed')
  }
}

/** 报修结果确认（提交或重试返回维修记录、核实查到）：失效缓存并进入结果面板。 */
function confirmedRecord(maintenance: MaintenanceView): void {
  invalidateEquipment()
  // 请求还在途时页面已卸载：结果仍算数（缓存已失效），记录保留给下次进入本页时核实，不写页面状态。
  if (unmounted) return
  forgetRecord()
  clearErrors()
  result.value = maintenance
  phase.value = 'success'
  panel.value = false
  showNote('unchecked')
}

function forgetRecord(): void {
  const current = record.value
  if (current) pendingCommands.remove(owner, { operation: current.operation, requestId: current.requestId })
  record.value = null
}

// 进入页面时已有本账号本器械的报修待核实记录（刷新、或从横幅进来）：接管后直接进待核实面板并自动核实一次。
// 核实只按请求编号查询，不依赖器械详情：详情加载失败或 404 时照常核实。
function adoptStoredForCurrent(): void {
  const id = equipmentId.value
  if (id === undefined) return
  const stored = findStoredFor(id)
  if (stored && adopt(stored)) void verify()
}

adoptStoredForCurrent()

// 同一路由记录内手改地址栏直跳其他器械（组件不重挂载）时整体重置：描述、待核实面板与结果面板都不带进新器械。
watch(equipmentId, () => {
  // 代号自增：在途的提交与核实醒来后不再写状态（无在途时自增没有副作用）。
  attempt += 1
  description.value = ''
  clearErrors()
  saveNotFound.value = false
  conflictLocked.value = false
  panel.value = false
  showNote('unchecked')
  record.value = null
  result.value = null
  phase.value = 'form'
  // 上一件器械的记录留在存储里；按新器械查找属于它的记录并接管。
  adoptStoredForCurrent()
})

onBeforeUnmount(() => { unmounted = true; attempt += 1 })
</script>
