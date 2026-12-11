<template>
  <div class="page">
    <RouterLink class="back" :to="ADMIN_EQUIPMENT_LIST_PATH">返回器械管理</RouterLink>

    <form class="sheet form" novalidate aria-label="器械建档" @submit.prevent="submit">
      <NoticeBar v-if="panel && note === 'found'" variant="warn" title="找到一件编号、名称与位置都一致的器械">
        <p>无法区分它是这次提交建立的，还是此前就有的同值记录；资产编号唯一，同一编号不能再建。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'conflict'" variant="err" title="这个资产编号已有器械">
        <p v-if="foundView">已有同编号的器械（名称「{{ foundView.name }}」、位置「{{ foundView.location }}」），与这次提交的内容不一致。它可能是这次提交建立后被别人改过，也可能是此前就有的；建档结果仍未确认。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel" variant="warn" title="录入结果待核实">
        <p>上次提交没有收到明确结果，器械可能已经建档。核对只按资产编号查询列表，不会重复提交。</p>
        <p v-if="note === 'notFound'">刚刚查询过，还没有查到这个资产编号的器械。可以稍后再核对，或按原内容重新提交。</p>
        <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>
      <NoticeBar v-else-if="formError || conflict" variant="err">
        <p v-if="formError">{{ formError }}</p>
        <p v-if="conflictHint">{{ conflictHint }}</p>
        <template v-if="conflict" #actions>
          <RouterLink class="btn btn-secondary" :to="equipmentDetailPath(conflict.equipmentId)">查看已有器械</RouterLink>
        </template>
      </NoticeBar>

      <p class="form__legend">带 * 的为必填项</p>
      <FormField id="equipment-asset-code" label="资产编号" required :hint="panel ? FROZEN_HINT : '最多 50 个字符，例如 TM-01；建档后不能修改，区分大小写。'" :error="errors.assetCode">
        <template #default="{ id, invalid, required, describedby }">
          <input
            :id="id"
            ref="assetCodeInput"
            v-model="assetCode"
            class="input"
            type="text"
            name="assetCode"
            autocomplete="off"
            :readonly="frozen"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>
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
        <template v-if="panel && note === 'found'">
          <button type="button" class="btn btn-primary" @click="viewFound">查看该器械</button>
          <RouterLink class="btn btn-secondary" :to="ADMIN_EQUIPMENT_LIST_PATH">返回器械列表</RouterLink>
        </template>
        <template v-else-if="panel && note === 'conflict'">
          <RouterLink class="btn btn-primary" :to="foundDetailPath">查看已有器械</RouterLink>
          <button type="button" class="btn btn-secondary" @click="unfreezeForNewCode">换一个资产编号</button>
        </template>
        <template v-else-if="panel">
          <button type="button" class="btn btn-primary" :disabled="busy" @click="verify">
            {{ phase === 'verifying' ? '正在核对…' : '刷新核对' }}
          </button>
          <button type="button" class="btn btn-secondary" :disabled="busy" @click="resubmit">
            {{ phase === 'submitting' ? '正在录入…' : '重新提交' }}
          </button>
        </template>
        <template v-else>
          <RouterLink class="btn btn-secondary" :to="ADMIN_EQUIPMENT_LIST_PATH">取消</RouterLink>
          <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在录入…' : '录入器械' }}</button>
        </template>
      </div>
      <p class="footnote">名称与位置建档后随时可以修改。</p>
    </form>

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
import { RouterLink, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../shared/api/errors'
import type { EntityId } from '../../../shared/api/types'
import { isEquipmentView, useEquipmentApi, type EquipmentInput, type EquipmentView } from '../api'
import { ADMIN_EQUIPMENT_LIST_PATH, equipmentDetailPath } from '../listQuery'
import { normalizeEquipmentInput, type EquipmentFormErrors } from '../validation'
import { useBeforeUnloadGuard } from '../beforeUnloadGuard'
import { useLeaveGuard } from '../../../shared/leaveGuard'

const FROZEN_HINT = '核实期间这三项不能修改。'
const CONFLICT_RETRY_HINT = '请换一个资产编号后再提交。'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按资产编号核对；
 * pending 核对后仍无结果，等用户核对或重新提交。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending'
/**
 * 待核实面板里的核对说明：unchecked 还没有核对结果，notFound 核对到尚未建档，failed 核对本身失败，
 * found 查到编号、名称与位置都一致的记录（无法区分是不是这次提交建立的），
 * conflict 查到同编号但名称或位置不同的记录。
 */
type Note = 'unchecked' | 'notFound' | 'failed' | 'found' | 'conflict'

const api = useEquipmentApi()
const queryClient = useQueryClient()
const router = useRouter()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const assetCode = ref('')
const name = ref('')
const location = ref('')
const errors = reactive<EquipmentFormErrors>({})
/** 资产编号输入框：conflict 面板解冻后把焦点移过去，让换编号的下一步直接可以输入。 */
const assetCodeInput = ref<HTMLInputElement | null>(null)

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(assetCode, () => {
  delete errors.assetCode
  conflict.value = null
  // 409 的表单级说明与「查看已有器械」链接都是针对提交的资产编号的：编号一改就一并撤下。
  if (lastRejected409.value) {
    lastRejected409.value = false
    formError.value = null
  }
})
watch(name, () => { delete errors.name })
watch(location, () => { delete errors.location })

const formError = ref<string | null>(null)
/** 最近一次明确拒绝是不是 409（资产编号已存在）；决定要不要附「请换一个资产编号」提示。 */
const lastRejected409 = ref(false)
const phase = ref<Phase>('form')
/** 是否处于待核实面板：上次提交结果未知，页面只提供核对与按原内容重新提交。 */
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 结果未知时冻结的原输入；重新提交复用这一份。 */
const frozenInput = ref<EquipmentInput | null>(null)
/** 核对查到的同编号器械：found 面板与 conflict 面板的「查看」动作都指向它。 */
const foundView = ref<EquipmentView | null>(null)
/** 409「资产编号已存在」时按资产编号查到的已有器械，用于提供「查看已有器械」链接。 */
const conflict = ref<{ assetCode: string; equipmentId: EntityId } | null>(null)
/**
 * 提交代号：开始一次提交或核对、卸载时自增；在途请求醒来后代号不一致就丢弃结果，
 * 不写页面状态（迟到的建档成功只让器械查询缓存失效）。
 */
let attempt = 0
/** 页面已卸载：之后请求才成功时只失效缓存。 */
let unmounted = false

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')
const frozen = computed(() => panel.value || submitting.value)
/** 表单里有未提交的内容且处于可编辑态时，离开页面要先确认；待核实与提交中直接离开。 */
const dirty = computed(() => !panel.value && phase.value === 'form'
  && (assetCode.value.trim() !== '' || name.value.trim() !== '' || location.value.trim() !== ''))
const leave = useLeaveGuard(dirty, '资产编号、名称和位置还没有录入，返回后需要重新填写。')
// 填了内容后整页刷新或关闭标签页同样先确认（待核实与提交中不拦），确认框由浏览器显示。
useBeforeUnloadGuard(dirty)

/** 409 时在表单顶部追加的操作提示；其余明确拒绝只显示后端说明。 */
const conflictHint = computed(() => (lastRejected409.value ? CONFLICT_RETRY_HINT : ''))
/** conflict 面板里「查看已有器械」链接的目标；查到的记录不在时不渲染链接。 */
const foundDetailPath = computed(() => (foundView.value ? equipmentDetailPath(foundView.value.id) : ADMIN_EQUIPMENT_LIST_PATH))

/** 让当前账号名下的器械查询缓存（列表、详情、维修记录）全部失效。 */
function invalidateEquipment(): void {
  void queryClient.invalidateQueries({ queryKey: ['equipment', owner] })
}

function clearErrors(): void {
  delete errors.assetCode
  delete errors.name
  delete errors.location
  formError.value = null
}

async function submit(): Promise<void> {
  if (busy.value) return
  clearErrors()
  conflict.value = null
  lastRejected409.value = false
  foundView.value = null
  note.value = 'unchecked'
  const normalized = normalizeEquipmentInput({ assetCode: assetCode.value, name: name.value, location: location.value })
  // 前端校验不通过时不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  const mine = ++attempt
  frozenInput.value = normalized.input
  phase.value = 'submitting'
  await send(normalized.input, mine, false)
}

/** 待核实面板里的「重新提交」：复用冻结的原输入。 */
async function resubmit(): Promise<void> {
  const input = frozenInput.value
  if (!input || busy.value) return
  const mine = ++attempt
  phase.value = 'submitting'
  await send(input, mine, true)
}

async function send(input: EquipmentInput, mine: number, isResubmit: boolean): Promise<void> {
  let view: EquipmentView
  try {
    view = await api.createEquipment(input)
  } catch (error) {
    // 在途期间卸载：迟到的明确失败与结果未知都不再写页面状态。
    if (mine !== attempt) return
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      if (error.payload.action === 'exit') {
        // exit 由全局处理跳服务不可用页；这里停住不再发请求。
        enterPanel()
        return
      }
      // 结果未知：只按资产编号核对，不再自动发第二次 POST。
      await verify()
      return
    }
    if (error.status === 401) {
      // 401 由全局处理器回登录页。
      return
    }
    if (isResubmit && error.status === 409) {
      // 重发被拒说明编号已被占用，但占用的可能正是首次（结果未知的）提交建立的那件器械：
      // 保持冻结先核对一次，由名称与位置的比对结果决定面板；首次提交的 409 才走可编辑冲突流程。
      await verify()
      return
    }
    rejected(error, mine)
    return
  }
  if (mine !== attempt) {
    // 迟到的成功：结果仍算数，失效缓存让列表与详情反映它；不再写页面状态。
    invalidateEquipment()
    return
  }
  // 2xx 但响应体不是器械对象（空串、null 等）：结果按未知处理，停在待核实面板。
  if (!isEquipmentView(view)) {
    enterPanel()
    return
  }
  confirmed(view)
}

/** 明确被拒绝（422 / 403 / 409）：表单恢复可编辑，保留已填内容。 */
async function rejected(error: ApiError, mine: number): Promise<void> {
  lastRejected409.value = error.status === 409
  phase.value = 'form'
  panel.value = false
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'assetCode' | 'name' | 'location'> = []
  for (const field of fields) {
    if (field === 'assetCode' || field === 'name' || field === 'location') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
  if (error.status === 409) {
    // 按资产编号查一次：查到已有器械时提供「查看已有器械」链接；查不到也按 409 提示处理。
    const input = frozenInput.value
    if (input) {
      try {
        const found = await findByAssetCode(input.assetCode)
        // 核对在途期间用户又发起了新的提交、或改动了资产编号（针对旧编号的链接不再适用）：这次 409 的结果不写页面。
        if (found && mine === attempt && !unmounted && assetCode.value.trim() === input.assetCode) conflict.value = { assetCode: input.assetCode, equipmentId: found.id }
      } catch {
        // 核对失败不影响 409 提示本身。
      }
    }
  }
}

function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
  foundView.value = null
}

/** 按资产编号核对建档结果：在列表结果里找 assetCode 精确相等（关键词是子串匹配）的器械。 */
async function findByAssetCode(code: string): Promise<EquipmentView | null> {
  let page = 1
  for (;;) {
    const result = await api.listEquipment({ page, pageSize: 100, keyword: code })
    // total 缺失或不是有限非负整数时无法判断还有没有下一页：停止翻页，按核对失败交给上层处理。
    if (typeof result.total !== 'number' || !Number.isFinite(result.total) || result.total < 0) {
      throw new Error('malformed page total')
    }
    const hit = result.items.find(item => item.assetCode === code)
    if (hit) return hit
    if (page * 100 >= result.total) return null
    page += 1
  }
}

/** 用户点「刷新核对」与结果未知后的自动核对都走这里。 */
async function verify(): Promise<void> {
  const input = frozenInput.value
  if (!input) return
  const mine = ++attempt
  panel.value = true
  phase.value = 'verifying'
  foundView.value = null
  try {
    const found = await findByAssetCode(input.assetCode)
    if (mine !== attempt) {
      // 迟到的核对结果：只失效缓存，不写页面状态。
      invalidateEquipment()
      return
    }
    phase.value = 'pending'
    if (!found) {
      foundView.value = null
      note.value = 'notFound'
      return
    }
    // 只凭资产编号命中不能确认是这次提交建立的：再比对冻结输入里的名称与位置。
    foundView.value = found
    note.value = found.name === input.name && found.location === input.location ? 'found' : 'conflict'
  } catch {
    if (mine !== attempt) return
    phase.value = 'pending'
    note.value = 'failed'
  }
}

/** found 面板里点「查看该器械」：进查到的那件器械的详情页。 */
function viewFound(): void {
  const found = foundView.value
  if (found) void router.push(equipmentDetailPath(found.id))
}

/** conflict 面板里点「换一个资产编号」：解冻表单，三项输入保留，焦点移到资产编号。 */
function unfreezeForNewCode(): void {
  panel.value = false
  phase.value = 'form'
  note.value = 'unchecked'
  foundView.value = null
  frozenInput.value = null
  lastRejected409.value = false
  formError.value = null
  assetCodeInput.value?.focus()
}

/** 建档已确认（POST 成功返回器械对象）：写入详情缓存并进入器械详情页。 */
function confirmed(view: EquipmentView): void {
  queryClient.setQueryData(['equipment', owner, 'detail', view.id], view)
  invalidateEquipment()
  if (unmounted) return
  void router.replace(equipmentDetailPath(view.id))
}

onBeforeUnmount(() => { unmounted = true; attempt += 1 })
</script>
