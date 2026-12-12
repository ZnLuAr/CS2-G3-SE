<template>
  <div class="page">
    <RouterLink class="back" :to="GIFT_RULES_PATH">返回赠卡规则列表</RouterLink>

    <form class="sheet form" novalidate aria-label="新建赠卡规则" @submit.prevent="submit">
      <NoticeBar v-if="panel && (note === 'unchecked' || note === 'notFound' || note === 'failed')" variant="warn" title="创建结果待核实">
        <p>上次提交没有收到明确结果，赠卡规则可能已经创建。核对只按触发课包查询列表，不会重复提交。</p>
        <p v-if="note === 'notFound'">刚刚查询过，这个课包还没有赠卡规则。可以稍后再核对；要再建一条，先返回修改后重新提交。</p>
        <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'found' && match" variant="warn" title="查到一条条款一致的赠卡规则">
        <p>编号 <span class="num">{{ match.id }}</span> 的规则条款与这次提交的内容一致。无法区分它是这次提交建立的，还是核对前就存在的同值记录。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'conflict' && match" variant="err" title="查到条款不同的赠卡规则">
        <p>这个课包已有赠卡规则（{{ giftTermsText(match) }}），与这次提交的内容不一致，这次提交没有确认创建。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'created' && match" variant="ok" title="赠卡规则已创建">
        <p>编号 <span class="num">{{ match.id }}</span> 的规则条款与这次提交的内容一致，这次提交已确认创建赠卡规则。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'recordMissing'" variant="warn" title="没有查到上次提交对应编号的规则">
        <p>上次提交没有建立赠卡规则（也可能随后被替换）。可以稍后再核对；要再建一条，先返回修改后重新提交。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'recordConflict' && match" variant="err" title="编号对应的规则条款与这次提交不一致">
        <p>编号 <span class="num">{{ match.id }}</span> 的规则条款是（{{ giftTermsText(match) }}），与这次提交的内容不一致。</p>
      </NoticeBar>
      <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

      <p class="form__legend">带 * 的为必填项</p>
      <GiftRuleTermsFields
        show-trigger
        :trigger-label="''"
        v-model:trigger-product-id="triggerProductId"
        v-model:reward-gym-card-product-id="rewardGymCardProductId"
        v-model:reward-quantity="rewardQuantity"
        v-model:activation-policy="activationPolicy"
        :errors="errors"
        :frozen="busy || panel"
      />

      <div class="form__actions">
        <template v-if="panel">
          <template v-if="note === 'found' || note === 'created' || note === 'recordConflict'">
            <button type="button" class="btn btn-primary" @click="openMatch">查看该规则</button>
            <RouterLink v-if="note === 'found' || note === 'created'" class="btn btn-secondary" :to="GIFT_RULES_PATH">返回规则列表</RouterLink>
            <button v-else type="button" class="btn btn-secondary" @click="backToForm">返回修改</button>
          </template>
          <template v-else-if="note === 'recordMissing'">
            <button type="button" class="btn btn-primary" :disabled="busy" @click="backToForm">返回修改</button>
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="verify">
              {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
            </button>
          </template>
          <template v-else-if="note === 'conflict'">
            <button type="button" class="btn btn-primary" @click="openMatch">查看该规则</button>
            <button type="button" class="btn btn-secondary" @click="backToForm">返回修改</button>
          </template>
          <template v-else>
            <button type="button" class="btn btn-primary" :disabled="busy" @click="verify">
              {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
            </button>
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="backToForm">返回修改</button>
          </template>
        </template>
        <template v-else>
          <RouterLink class="btn btn-secondary" :to="GIFT_RULES_PATH">取消</RouterLink>
          <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在创建…' : '创建规则' }}</button>
        </template>
      </div>
      <p class="footnote">
        新建的规则版本 1 默认启用；停售的课包不能带出启用的版本。<template v-if="panel && note !== 'found' && note !== 'created'">返回修改后，再次点击「创建规则」是新的提交：若上一次实际已成功，服务端会给出「已存在版本」的明确拒绝。</template>
      </p>
    </form>

    <ConfirmDialog
      v-if="leaveConfirming"
      v-model:open="leaveConfirming"
      title="放弃已填写的内容？"
      :message="leaveMessage"
      confirm-label="放弃"
      cancel-label="继续填写"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../../shared/api/errors'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import {
  giftRuleDetailPath, GIFT_RULES_PATH,
} from '../listQuery'
import {
  giftTermsText, isGiftRulePage, isGiftRuleView, malformedGiftRuleView, useGiftRulesApi,
  type GiftActivationPolicy, type GiftRuleCreateInput, type GiftRuleView,
} from '../api'
import { normalizeGiftTerms, sameGiftTerms, type GiftRuleFormErrors } from '../validation'
import GiftRuleTermsFields from '../components/GiftRuleTermsFields.vue'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在核对；pending 核对后停在待核实面板。
 * 面板不提供「重新提交」；「返回修改」后再次点击「创建规则」是用户显式发起的新提交——
 * 若上一次实际已成功，这次会得到「该课包已存在版本」的明确拒绝，不会建出第二条。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending'
/**
 * 待核实面板的核对说明：unchecked 还没有核对结果；failed 查询本身失败；
 * 按触发课包核对的三态：notFound 课包还没有规则、found 最新版本条款一致（无法区分是不是这次建的）、
 * conflict 已有规则但条款不同；按编号核对的三态（编号来自服务端回填，能确定对应关系）：
 * created 一致确认已创建、recordMissing 编号不存在、recordConflict 编号对应的条款与这次提交不一致。
 */
type Note = 'unchecked' | 'notFound' | 'failed' | 'found' | 'conflict' | 'created' | 'recordMissing' | 'recordConflict'

/** 核对用的冻结输入：提交发出时记下规范化后的条款；服务端以 503 verify 回填新规则编号时一并记下。 */
interface FrozenCreate {
  input: GiftRuleCreateInput
  recordId: string | null
}

const api = useGiftRulesApi()
const router = useRouter()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

const triggerProductId = ref<string | null>(null)
const rewardGymCardProductId = ref<string | null>(null)
const rewardQuantity = ref('1')
const activationPolicy = ref<GiftActivationPolicy>('immediate')

const errors = reactive<GiftRuleFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 核对查到的规则视图：面板正文与「查看该规则」都用它。 */
const match = ref<GiftRuleView | null>(null)
/** 结果未知的这次提交的冻结输入；「返回修改」之前一直保留。 */
let frozenCreate: FrozenCreate | null = null

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(triggerProductId, () => { delete errors.triggerProductId })
watch(rewardGymCardProductId, () => { delete errors.rewardGymCardProductId })
watch(rewardQuantity, () => { delete errors.rewardQuantity })

function clearErrors(): void {
  delete errors.triggerProductId
  delete errors.rewardGymCardProductId
  delete errors.rewardQuantity
  formError.value = null
}

/** 校验草稿：触发课包未选或奖励条款不合法时不发请求，错误显示在对应字段行内。 */
function normalize(): { input: GiftRuleCreateInput | null; errors: GiftRuleFormErrors } {
  const fieldErrors: GiftRuleFormErrors = {}
  if (triggerProductId.value === null) fieldErrors.triggerProductId = '请选择触发课包产品。'
  const terms = normalizeGiftTerms({
    rewardGymCardProductId: rewardGymCardProductId.value,
    rewardQuantity: rewardQuantity.value,
    activationPolicy: activationPolicy.value,
  })
  Object.assign(fieldErrors, terms.errors)
  if (!terms.terms || triggerProductId.value === null) return { input: null, errors: fieldErrors }
  return {
    input: {
      triggerProductId: triggerProductId.value,
      rewardGymCardProductId: terms.terms.rewardGymCardProductId,
      rewardQuantity: terms.terms.rewardQuantity,
      activationPolicy: terms.terms.activationPolicy,
    },
    errors: fieldErrors,
  }
}

async function submit(): Promise<void> {
  if (busy.value || panel.value) return
  clearErrors()
  const normalized = normalize()
  // 前端校验不通过时不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  const current: FrozenCreate = { input: normalized.input, recordId: null }
  frozenCreate = current
  phase.value = 'submitting'
  try {
    const view = await api.createGiftRule(current.input)
    // 2xx 但响应体不是规则对象（空响应体、形状不对）：结果按未知处理，不写缓存、不跳转。
    if (!isGiftRuleView(view)) {
      enterPanel()
      return
    }
    confirmed(current, view)
  } catch (error) {
    // 接口适配之外抛出的异常同样按结果未知处理：停在待核实面板等用户核对，不自动重发。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      enterPanel()
      // 503 verify 且服务端回填了新规则编号：回填后走 verify() 自动核对一次，读取失败由它落「暂时无法查询」，
      // 用户可再查或返回修改。其他未知结果（网络错误、无编号的 5xx）停面板等用户点「再查一次」按触发课包核对。
      if (error.payload.action === 'verify' && error.status !== 401 && error.payload.recordId !== null) {
        current.recordId = error.payload.recordId
        await verify()
      }
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（422 / 403 / 409）：表单恢复可编辑，保留已填内容。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: string[] = []
  for (const field of fields) {
    if (field === 'triggerProductId' || field === 'rewardGymCardProductId' || field === 'rewardQuantity' || field === 'activationPolicy') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况（409、403 等）在表单顶部显示后端原句。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

/** 进入待核实面板：表单冻结为提交值，只提供核对，不提供重发。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
  match.value = null
}

/** 「返回修改」：退出面板，表单恢复可编辑，内容保留。 */
function backToForm(): void {
  panel.value = false
  phase.value = 'form'
  match.value = null
}

/** 「再查一次」的核对入口：有服务端回填编号时按编号核对，否则按触发课包查列表核对。 */
async function verify(): Promise<void> {
  const current = frozenCreate
  if (!current) return
  panel.value = true
  phase.value = 'verifying'
  try {
    if (current.recordId !== null) await verifyByRecordId(current)
    else await verifyByTrigger(current)
  } catch {
    // 查询失败（网络、5xx、形状不对）：这次核对不算数，面板说明暂时无法查询。
    phase.value = 'pending'
    note.value = 'failed'
  }
}

/**
 * 按服务端回填的新规则编号重读详情，与冻结输入逐字段比对：一致按 created 确认创建并写详情缓存；
 * 编号不存在按 recordMissing 处理；条款不一致按 recordConflict 处理。查询失败时抛错，由调用方按 failed 处理。
 */
async function verifyByRecordId(current: FrozenCreate): Promise<void> {
  phase.value = 'verifying'
  let view: unknown
  try {
    view = await api.getGiftRule(current.recordId as string)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      phase.value = 'pending'
      note.value = 'recordMissing'
      return
    }
    throw error
  }
  if (!isGiftRuleView(view)) throw malformedGiftRuleView()
  match.value = view
  if (!createMatches(current, view)) {
    phase.value = 'pending'
    note.value = 'recordConflict'
    return
  }
  // 编号来自这次提交的 503 verify 响应，读数又与提交一致：确认已创建，读到的视图写进详情缓存。
  queryClient.setQueryData(['gift-rules', owner, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['gift-rules', owner] })
  phase.value = 'pending'
  note.value = 'created'
}

/**
 * 按触发课包查列表核对：列表里该课包的最新版本条款与提交一致按 found 处理（无法区分是不是这次建的），
 * 有规则但条款不同按 conflict 处理，没有规则按 notFound 处理。查询失败时抛错，由调用方按 failed 处理。
 */
async function verifyByTrigger(current: FrozenCreate): Promise<void> {
  const page = await api.listGiftRules({ page: 1, pageSize: 100, triggerProductId: current.input.triggerProductId })
  if (!isGiftRulePage(page)) throw malformedGiftRuleView()
  const latest = page.items.reduce<GiftRuleView | null>((best, item) => (best === null || item.version > best.version ? item : best), null)
  if (latest === null) {
    phase.value = 'pending'
    note.value = 'notFound'
    return
  }
  match.value = latest
  phase.value = 'pending'
  note.value = createMatches(current, latest) ? 'found' : 'conflict'
}

/** 读到的规则与冻结输入是否一致：触发产品相同，奖励条款逐字段比对。 */
function createMatches(current: FrozenCreate, view: GiftRuleView): boolean {
  return view.triggerProductId === current.input.triggerProductId && sameGiftTerms(current.input, view)
}

/** found / created / conflict 面板的「查看该规则」：进对应编号的详情页（面板期间的离开守卫放行这次跳转）。 */
function openMatch(): void {
  if (!match.value) return
  redirecting.value = true
  void router.push(giftRuleDetailPath(match.value.id))
}

/** 创建成功：写详情缓存、失效本账号的规则查询，替换地址栏进详情页。 */
function confirmed(current: FrozenCreate, view: GiftRuleView): void {
  redirecting.value = true
  queryClient.setQueryData(['gift-rules', owner, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['gift-rules', owner] })
  phase.value = 'form'
  void router.replace(giftRuleDetailPath(view.id))
}

/** 表单里有未提交内容或停在待核实面板时，离开页面要先确认；创建成功跳详情是本次操作的一部分，放行。 */
const dirty = computed(() => triggerProductId.value !== null
  || rewardGymCardProductId.value !== null
  || rewardQuantity.value.trim() !== '1'
  || activationPolicy.value !== 'immediate')
const redirecting = ref(false)
const { confirming: leaveConfirming, resolveLeave, message: leaveMessage } = useLeaveGuard(
  computed(() => !redirecting.value && (dirty.value || panel.value)),
  '赠卡条款还没有提交，离开后需要重新填写。',
)
</script>
