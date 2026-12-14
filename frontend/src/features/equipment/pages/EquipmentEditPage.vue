<template>
  <div class="page">
    <RouterLink class="back" :to="backPath">返回器械详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这件器械" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="ADMIN_EQUIPMENT_LIST_PATH">返回器械管理</RouterLink>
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
      <!-- 已有资料后后台刷新失败：保留表单，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="器械资料刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />

      <!-- 保存成功后的结果态：说明已保存的名称与位置，提供返回入口 -->
      <section v-if="saved && result" class="sheet result-block" aria-label="保存结果">
        <NoticeBar variant="ok" title="资料已保存">
          <p v-if="resultStale">保存已生效，最新资料暂时读取失败，下面显示的是保存当时的资料。</p>
          <p v-else>名称与位置已保存，当前值如下。</p>
        </NoticeBar>
        <dl class="kv">
          <dt>名称</dt>
          <dd>{{ result.name }}</dd>
          <dt>位置</dt>
          <dd>{{ result.location }}</dd>
        </dl>
        <div class="form__actions">
          <RouterLink class="btn btn-primary" :to="equipmentDetailPath(result.id)">查看器械详情</RouterLink>
          <RouterLink class="btn btn-secondary" :to="ADMIN_EQUIPMENT_LIST_PATH">返回器械管理</RouterLink>
        </div>
      </section>

      <form v-else class="sheet form" novalidate aria-label="修改器械资料" @submit.prevent="submit">
        <NoticeBar v-if="panel" variant="warn" title="保存结果待核实">
          <p>上次保存没有收到明确结果。核对只查询器械详情，不会重复提交。</p>
          <p v-if="note === 'notFound'">刚刚核对过，这次保存还没有生效。</p>
          <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
          <p v-if="retryRejection">这次重新保存没有被接受：{{ retryRejection }}</p>
          <p v-if="retryBlocked">{{ RETRY_BLOCKED_HINT }}</p>
        </NoticeBar>
        <NoticeBar v-if="!panel && noChange" variant="info">{{ NO_CHANGE_HINT }}</NoticeBar>
        <!-- 冲突提示条在待核实面板里也显示：面板开着时主按钮是「刷新核对」，这里的「以我的修改保存」降为次按钮。 -->
        <NoticeBar v-if="hasConflict" variant="err" title="保存前请先处理冲突">
          <p v-if="conflict.name !== null">名称已被他人改为「{{ conflict.name }}」，您改成了「{{ name }}」。</p>
          <p v-if="conflict.location !== null">位置已被他人改为「{{ conflict.location }}」，您改成了「{{ location }}」。</p>
          <template #actions>
            <button type="button" class="btn btn-secondary" @click="discardMine">放弃我的修改</button>
            <button type="button" :class="panel ? 'btn btn-secondary' : 'btn btn-primary'" @click="saveMine">以我的修改保存</button>
          </template>
        </NoticeBar>
        <NoticeBar v-if="!panel && formError" variant="err">{{ formError }}</NoticeBar>

        <p class="form__legend">带 * 的为必填项</p>
        <div class="field">
          <span class="field__label">资产编号</span>
          <span class="field__hint">资产编号建档后不能修改。</span>
          <p class="field__value num">{{ data.assetCode }}</p>
        </div>
        <FormField id="equipment-name" label="名称" required :hint="panel ? FROZEN_HINT : '1～100 个字符，例如「跑步机 01」。'" :error="errors.name">
          <template #default="{ id, invalid, required, describedby }">
            <input
              :id="id"
              v-model="name"
              class="input"
              type="text"
              name="name"
              autocomplete="off"
              :readonly="frozen"
              :aria-invalid="invalid"
              :aria-required="required"
              :aria-describedby="describedby"
            />
          </template>
        </FormField>
        <FormField id="equipment-location" label="位置" required :hint="panel ? FROZEN_HINT : '1～100 个字符，例如「一楼有氧区」。'" :error="errors.location">
          <template #default="{ id, invalid, required, describedby }">
            <input
              :id="id"
              v-model="location"
              class="input"
              type="text"
              name="location"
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
            <!-- 有未处理的冲突字段时不能重新保存：没选定的竞争值不能被整体覆盖，先在冲突提示条里做选择。
                 核对期间资料被别处更新过、重新读取没有成功时同样不能重新保存（见提示条里的说明）。 -->
            <button type="button" class="btn btn-secondary" :disabled="busy || hasConflict || retryBlocked" @click="submit">
              {{ phase === 'submitting' ? '正在保存…' : '重新保存' }}
            </button>
          </template>
          <template v-else>
            <RouterLink class="btn btn-secondary" :to="backPath">取消</RouterLink>
            <!-- 有未处理的冲突字段时保存被拦下，主按钮让位给冲突提示条里的「以我的修改保存」。 -->
            <button v-if="hasConflict" type="submit" class="btn btn-secondary" disabled>保存</button>
            <button v-else type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在保存…' : '保存' }}</button>
          </template>
        </div>
        <p class="footnote">只改名称或位置其中一项也可以保存。</p>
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
import ErrorState from '../../../shared/components/ErrorState.vue'
import FormField from '../../../shared/components/FormField.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { isEquipmentView, useEquipmentApi, type EquipmentUpdateInput, type EquipmentView } from '../api'
import { ADMIN_EQUIPMENT_LIST_PATH, equipmentDetailPath } from '../listQuery'
import { normalizeEquipmentUpdateInput, type EquipmentFormErrors } from '../validation'
import { useBeforeUnloadGuard } from '../beforeUnloadGuard'
import { useLeaveGuard } from '../../../shared/leaveGuard'

const FROZEN_HINT = '核实期间这两项不能修改。'
const NO_CHANGE_HINT = '名称和位置与当前资料相同，没有需要保存的改动。'
const RETRY_BLOCKED_HINT = '核对期间资料被别处更新过，重新核对成功前不能重新保存。'

/**
 * 页面阶段：form 填写；submitting 正在发 PUT；verifying 正在按详情核对；
 * pending 核对后仍未生效；success 已保存。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的核对说明：unchecked 还没有核对结果，notFound 核对到尚未生效，failed 核对本身失败。 */
type Note = 'unchecked' | 'notFound' | 'failed'

const api = useEquipmentApi()
const queryClient = useQueryClient()
const route = useRoute()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

/** 要编辑的器械编号：路由参数不合法时不发请求，页面按「没有找到这件器械」处理。 */
const equipmentId = computed<EntityId | undefined>(() => {
  const param = route.params.equipmentId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// 详情查询键与详情页一致：从这里保存成功后写回的视图能让详情页直接复用。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['equipment', owner, 'detail', equipmentId],
  queryFn: ({ queryKey, signal }) => api.getEquipment(queryKey[3] as EntityId, signal),
  enabled: computed(() => equipmentId.value !== undefined),
})

/** 详情查询的 404；保存期间器械被删除（PUT 404）也翻这个标志，两种来源共用同一展示。 */
const saveNotFound = ref(false)
const notFound = computed(() => equipmentId.value === undefined || saveNotFound.value
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

const notFoundMessage = computed(() => {
  if (equipmentId.value !== undefined) return '这件器械的档案不存在，请从器械列表重新进入。'
  return '器械编号应是不以 0 开头的正整数，请从器械列表重新进入。'
})

const backPath = computed(() => (equipmentId.value ? equipmentDetailPath(equipmentId.value) : ADMIN_EQUIPMENT_LIST_PATH))

const name = ref('')
const location = ref('')
const errors = reactive<EquipmentFormErrors>({})
/** 最近一次拿到的服务端值：与表单值比较得出哪些字段是用户改过的，也是提交时未改字段的取值来源。 */
const baseline = reactive({ name: '', location: '' })
/**
 * 用户改过的字段又被后台刷新改了：值为服务端推来的新值，保留到用户选择以哪边为准
 * （「以我的修改保存」或「放弃我的修改」），期间提交被拦下。
 */
const conflict = reactive<{ name: string | null; location: string | null }>({ name: null, location: null })
/** 数据只在第一次拿到详情时回填；之后的后台刷新不再整体覆盖，按字段跟随或记冲突。 */
let hydrated = false

// 表单值与最近一次服务端值按提交时发出的值比较（去掉首尾空白，见 normalizeEquipmentUpdateInput）：
// 只多了首尾空白的草稿发出的仍是服务端值，不算改过。
watch(name, current => {
  delete errors.name
  noChange.value = false
  // 草稿改回了与服务端相同的值：没有竞争值了，撤掉这个字段上的冲突。
  if (current.trim() === baseline.name) conflict.name = null
})
watch(location, current => {
  delete errors.location
  noChange.value = false
  if (current.trim() === baseline.location) conflict.location = null
})
// 回填用 watch 而不是 onMount：首次详情到达时组件已挂载，直接在回调里填入并记住。
watch(data, (value) => {
  if (!value) return
  if (!hydrated) {
    hydrated = true
    name.value = value.name
    location.value = value.location
  } else {
    trackServerValue(value)
  }
  baseline.name = value.name
  baseline.location = value.location
}, { immediate: true })

/**
 * 让一份服务端视图按字段进入表单跟踪：与最近一次服务端值不同的字段上，用户没改过就让表单跟随；
 * 用户改过且草稿与新值不同的记冲突（值为服务端推来的新值，由用户选择以哪边为准）；
 * 草稿已经等于新值的不算竞争，连已有的冲突一并撤掉。后台刷新与核实取回的视图都走这里。
 * 草稿按提交时发出的值（去掉首尾空白）比较：只多了首尾空白的草稿等于服务端值，不算用户改过。
 */
function trackServerValue(view: EquipmentView): void {
  const draftName = name.value.trim()
  const draftLocation = location.value.trim()
  if (view.name !== baseline.name) {
    if (draftName === baseline.name) name.value = view.name
    else if (draftName === view.name) conflict.name = null
    else conflict.name = view.name
  }
  if (view.location !== baseline.location) {
    if (draftLocation === baseline.location) location.value = view.location
    else if (draftLocation === view.location) conflict.location = null
    else conflict.location = view.location
  }
}

const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 结果未知时冻结的提交值：待核实面板核对「这次要改的字段是否已是这个值」时用它比对。 */
const frozenInput = ref<EquipmentUpdateInput | null>(null)
/** 发出那次提交时的服务端值快照：与 frozenInput 逐字段比较得出用户要改的字段。 */
const frozenBaseline = ref<{ name: string; location: string } | null>(null)
const result = ref<EquipmentView | null>(null)
/** 表单值与最近一次服务端值相同、这次提交没有可保存的改动：表单顶部给一句说明；用户改动任一字段或再次提交时清掉。 */
const noChange = ref(false)
/**
 * 核对期间详情缓存被别的查询写过（如后台刷新）：核对取回的视图可能比缓存里的旧，页面没有按它下结论而是重新读取；
 * 重新读取成功之前「重新保存」不可用，避免按过期的值组请求。
 */
const retryBlocked = ref(false)
/**
 * 待核实面板里「重新保存」被明确拒绝时记下的后端原句：这次拒绝只针对重发的这一次，
 * 上一次保存的结果仍然未知，所以面板与核对说明保留，拒绝原因单独显示。
 */
const retryRejection = ref<string | null>(null)
/**
 * 保存成功后重新读取最新资料失败：结果面板显示的是保存响应里的资料（保存当时的值，可能已不是当前值），
 * 面板里的说明换成这一情况；进入结果态时复位。
 */
const resultStale = ref(false)
/**
 * 提交代号：开始一次提交或核对、换器械、卸载时自增；在途请求醒来后代号不一致就丢弃结果，
 * 不写页面状态（迟到的保存成功只让器械查询缓存失效）。
 */
let attempt = 0
/** 页面已卸载：之后请求才成功时只失效缓存。 */
let unmounted = false

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')
const frozen = computed(() => panel.value || submitting.value)
const saved = computed(() => phase.value === 'success')
/** 按字段判断用户是否改过：表单值去掉首尾空白后不等于最近一次服务端值的字段算改过（改回原值不算）。 */
const edited = computed(() => ({ name: name.value.trim() !== baseline.name, location: location.value.trim() !== baseline.location }))
const hasConflict = computed(() => conflict.name !== null || conflict.location !== null)
/** 回填后用户有改动且处于可编辑态时，离开页面要先确认；待核实与提交中直接离开。 */
const dirty = computed(() => !panel.value && phase.value === 'form' && hydrated
  && data.value !== undefined
  && (edited.value.name || edited.value.location))
const leave = useLeaveGuard(dirty, '名称和位置还没有保存，返回后需要重新填写。')
// 填了内容后整页刷新或关闭标签页同样先确认（待核实与提交中不拦），确认框由浏览器显示。
useBeforeUnloadGuard(dirty)

/** 让当前账号名下的器械查询缓存（列表、详情、维修记录）全部失效。 */
function invalidateEquipment(): void {
  void queryClient.invalidateQueries({ queryKey: ['equipment', owner] })
}

function clearErrors(): void {
  delete errors.name
  delete errors.location
  formError.value = null
}

async function submit(): Promise<void> {
  const id = equipmentId.value
  if (!id || busy.value) return
  // 有未处理的冲突字段时不发请求：先让用户在冲突提示条里选择以哪边保存。
  if (hasConflict.value) return
  clearErrors()
  const normalized = normalizeEquipmentUpdateInput({ name: name.value, location: location.value })
  // 前端校验不通过时不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  // 表单值与最近一次服务端值相同：没有需要保存的改动，不发请求（结果未知时凭空提交会让核对没有可比的字段）。
  // 待核实面板里表单值回到了服务端值（如「放弃我的修改」之后）同样如此：没有可重新保存的内容，关面板回表单态。
  if (normalized.input.name === baseline.name && normalized.input.location === baseline.location) {
    noChange.value = true
    if (panel.value) closePanel()
    return
  }
  noChange.value = false
  const mine = ++attempt
  // 面板里再次重新保存：上一次重发被拒的说明说的不是这一次，先清掉（这一次再被拒时重新显示）。
  if (panel.value) retryRejection.value = null
  // 表单与待核实面板里的「重新保存」都走这里：载荷取表单当前值——没改的字段已跟随最新服务端值，
  // 改过且无冲突的字段是用户的值，「放弃我的修改」过的字段是服务端值。
  frozenInput.value = normalized.input
  frozenBaseline.value = { name: baseline.name, location: baseline.location }
  phase.value = 'submitting'
  await send(id, normalized.input, mine)
}

/** 冲突提示条里的「以我的修改保存」：清掉冲突标志后按表单值提交。 */
async function saveMine(): Promise<void> {
  conflict.name = null
  conflict.location = null
  await submit()
}

/** 冲突提示条里的「放弃我的修改」：冲突字段的表单值恢复为服务端值。 */
function discardMine(): void {
  if (conflict.name !== null) name.value = baseline.name
  if (conflict.location !== null) location.value = baseline.location
  conflict.name = null
  conflict.location = null
}

async function send(id: EntityId, input: EquipmentUpdateInput, mine: number): Promise<void> {
  // 发出 PUT 之前的详情缓存引用：请求在途期间缓存被别的查询写过时，成功后不直接写入响应里的资料。
  const detailKey = ['equipment', owner, 'detail', id] as const
  const cachedBefore = queryClient.getQueryData(detailKey)
  let view: EquipmentView
  try {
    view = await api.updateEquipment(id, input)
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
      // 保存期间器械被删除：按「没有找到这件器械」处理；详情查询本身没有失败，翻本地标志。
      phase.value = 'form'
      panel.value = false
      saveNotFound.value = true
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        enterPanel()
        return
      }
      // 结果未知：只按详情核对，不再自动发第二次 PUT。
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
  if (!isEquipmentView(view)) {
    enterPanel()
    return
  }
  if (queryClient.getQueryData(detailKey) !== cachedBefore) {
    // PUT 在途期间详情缓存被别的查询写过（如窗口重新聚焦触发的后台刷新已读到另一位管理员改过的位置）：
    // 响应里的资料是保存当时的值，可能比缓存里的旧，不写入；重新读取当前资料，按读回的值进入结果态，
    // 读取期间页面保持只读。
    const reread = await refetch()
    if (mine !== attempt) {
      invalidateEquipment()
      return
    }
    if (!reread.isError && isEquipmentView(reread.data)) {
      confirmed(reread.data)
      return
    }
    // 读取失败：保存已经生效，仍按成功处理。缓存里是期间别的查询写入的资料，不拿响应覆盖，只让查询失效后重取；
    // 结果面板显示响应里的资料并换一句说明。
    showResult(view)
    resultStale.value = true
    return
  }
  confirmed(view)
}

/**
 * 明确被拒绝（422 / 403）。首次提交被拒：表单恢复可编辑，保留已填内容。
 * 待核实面板里的「重新保存」被拒：只拒绝重发的这一次，上一次保存的结果仍然未知，
 * 面板与原有核对说明保留，拒绝原因单独显示（见 retryRejection）。
 */
function rejected(error: ApiError): void {
  if (panel.value) {
    phase.value = 'pending'
    retryRejection.value = error.payload.message
    return
  }
  phase.value = 'form'
  panel.value = false
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'name' | 'location'> = []
  for (const field of fields) {
    if (field === 'name' || field === 'location') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
  retryBlocked.value = false
  retryRejection.value = null
}

/** 待核实面板里表单值已回到服务端值：没有可重新保存的内容，关面板回表单态。 */
function closePanel(): void {
  phase.value = 'form'
  panel.value = false
  note.value = 'unchecked'
  retryRejection.value = null
  frozenInput.value = null
  frozenBaseline.value = null
}

/**
 * 按详情核对保存是否已生效。取回的视图先写进详情缓存并按字段进入跟踪（可能记下冲突、没改的
 * 字段跟随新值），再下结论：只有用户要改的字段（提交值不等于发出时的服务端值）都已是提交值
 * 才算已保存；否则停在待核实面板（冲突提示条会同时显示）。
 * 发请求前记下详情缓存的引用（查询库对内容相同的结果保留原引用）：核对期间缓存被别的查询写过时
 * （如窗口重新聚焦触发的后台刷新取回了更新的资料），核对取回的视图可能比它旧，不写入、不按它跟踪
 * 与下结论，改为重新读取（见 rereadDetail）。
 * 核对期间另有一个详情读取在途时，这个读取取数可能早于这次核对：写入核实视图之前先取消它，等取消结束后
 * 再查一次代号归属与缓存引用。
 */
async function verify(): Promise<void> {
  const id = equipmentId.value
  if (!id || !frozenInput.value || !frozenBaseline.value) return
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
      phase.value = 'pending'
      note.value = 'failed'
      return
    }
    if (queryClient.getQueryData(detailKey) !== cachedBefore) {
      await rereadDetail(mine)
      return
    }
    // 写入之前先取消在途的详情读取（如窗口重新聚焦触发的后台刷新）：它取数可能早于这次核对，迟到后会把
    // 刚写入的核实视图盖回旧值，表单跟着回到旧值且不出现冲突提示，之后的「重新保存」会把别人的修改盖掉。
    await queryClient.cancelQueries({ queryKey: detailKey, exact: true })
    // 等待取消期间页面可能已换器械或卸载：核实结果只让器械查询失效，不再写缓存与页面状态。
    if (mine !== attempt) {
      invalidateEquipment()
      return
    }
    // 等待期间缓存也可能又被别的查询写过：同样不写入，改为重新读取。
    if (queryClient.getQueryData(detailKey) !== cachedBefore) {
      await rereadDetail(mine)
      return
    }
    queryClient.setQueryData(detailKey, view)
    trackServerValue(view)
    retryBlocked.value = false
    conclude(view)
  } catch (error) {
    if (mine !== attempt) return
    phase.value = 'pending'
    // 核对请求被取消（会话清除时客户端中止旧请求）：不算核对失败，待核实面板保留、核对说明不变。
    if (!axios.isCancel(error)) note.value = 'failed'
  }
}

/**
 * 核对期间详情缓存被别的查询写过：核对取回的视图可能比缓存里的旧，不写入、不按它下结论，改为让详情
 * 查询重新读取，重新读取期间保持核对中；重新读取失败时停在待核实面板说明暂时无法查询，
 * 「重新保存」保持不可用。
 */
async function rereadDetail(mine: number): Promise<void> {
  retryBlocked.value = true
  const reread = await refetch()
  if (mine !== attempt) return
  if (reread.isError || !isEquipmentView(reread.data)) {
    phase.value = 'pending'
    note.value = 'failed'
    return
  }
  // 重新读取的结果已由查询写回缓存（表单随 watch 跟随）；这里再按它跟踪一次并下结论。
  trackServerValue(reread.data)
  retryBlocked.value = false
  conclude(reread.data)
}

/** 按一份已进入表单跟踪的服务端视图下结论：用户要改的字段都已是提交值才算已保存，否则停在待核实面板。 */
function conclude(view: EquipmentView): void {
  const input = frozenInput.value
  const baselineAtSend = frozenBaseline.value
  if (!input || !baselineAtSend) return
  const applied = (['name', 'location'] as const)
    .filter(field => input[field] !== baselineAtSend[field])
    .every(field => view[field] === input[field])
  if (applied) {
    confirmed(view)
    return
  }
  phase.value = 'pending'
  note.value = 'notFound'
}

/** 保存已确认（提交成功或核对生效）：把这份资料写进详情缓存，再让器械查询失效并进入结果态。 */
function confirmed(view: EquipmentView): void {
  queryClient.setQueryData(['equipment', owner, 'detail', view.id], view)
  showResult(view)
}

/**
 * 保存已确认：让器械查询缓存失效；页面仍挂载时清掉错误与冲突、进入结果态并显示这份资料。
 * 响应里的资料可能已不是当前值时不写详情缓存，只走这里。
 */
function showResult(view: EquipmentView): void {
  invalidateEquipment()
  if (unmounted) return
  clearErrors()
  conflict.name = null
  conflict.location = null
  result.value = view
  resultStale.value = false
  phase.value = 'success'
  panel.value = false
  note.value = 'unchecked'
  retryBlocked.value = false
  retryRejection.value = null
  noChange.value = false
}

// 同一路由记录内换到另一件器械（组件不重挂载）时整体重置：回填、待核实面板与结果态都不带进新器械。
watch(equipmentId, () => {
  // 代号自增：在途的提交与核对醒来后不再写状态（无在途时自增没有副作用）。
  attempt += 1
  hydrated = false
  name.value = ''
  location.value = ''
  baseline.name = ''
  baseline.location = ''
  conflict.name = null
  conflict.location = null
  clearErrors()
  // 上一件器械保存期的 404 标志不随详情查询成功清除，这里一并撤下，避免对实际存在的器械误显「没有找到」。
  saveNotFound.value = false
  panel.value = false
  note.value = 'unchecked'
  frozenInput.value = null
  frozenBaseline.value = null
  result.value = null
  phase.value = 'form'
  noChange.value = false
  retryBlocked.value = false
  retryRejection.value = null
})

onBeforeUnmount(() => { unmounted = true; attempt += 1 })
</script>
