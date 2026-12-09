<template>
  <div class="page">
    <RouterLink v-if="!notFound" class="back" :to="detailPath">返回规则详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这条赠卡规则" message="这条赠卡规则不存在或已不可见，请从赠卡规则列表重新进入。">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="GIFT_RULES_PATH">返回规则列表</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载赠卡规则详情…" />
    <ErrorState
      v-else-if="isError && !data"
      :title="forbidden ? '没有权限查看赠卡规则' : '赠卡规则详情加载失败'"
      :message="forbidden ? '赠卡规则管理只对管理员开放。' : loadFailureMessage(error)"
      :retryable="!forbidden"
      retry-label="重试"
      @retry="refetch()"
    >
      <template v-if="forbidden" #actions>
        <RouterLink class="btn btn-secondary" :to="roleHome.admin">返回首页</RouterLink>
      </template>
    </ErrorState>

    <form v-else-if="data" class="sheet form" novalidate aria-label="替换赠卡规则" @submit.prevent="submit">
      <!-- 已有资料后后台刷新失败：保留下方表单与已填内容，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="赠卡规则详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="panel && (note === 'unchecked' || note === 'notFound' || note === 'failed' || note === 'recordMissing')" variant="warn" title="替换结果待核实">
        <p>上次替换没有收到明确结果，可能已经建立了新版本。核对只查询这个课包的规则版本，不会重复提交。</p>
        <p v-if="note === 'notFound'">这个课包的最新版本仍是替换前的版本，上次替换没有建立新版本。可以返回修改后重新提交。</p>
        <p v-else-if="note === 'recordMissing'">没有查到上次提交对应编号的规则版本。可以稍后再核对；要再试一次，先返回修改后重新提交。</p>
        <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'found' && match" variant="warn" title="查到条款一致的新版本">
        <p>编号 <span class="num">{{ match.id }}</span>（版本 <span class="num">{{ match.version }}</span>）的条款与这次提交一致。无法区分它是这次替换建立的，还是核对前就存在的同值版本。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'conflict' && match" variant="err" title="最新版本的条款与这次提交不一致">
        <p>这个课包的最新版本（版本 <span class="num">{{ match.version }}</span>）条款是（{{ giftTermsText(match) }}），与这次提交的内容不一致，这次替换没有确认建立新版本。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'created' && match" variant="ok" title="新版本已建立">
        <p>编号 <span class="num">{{ match.id }}</span>（版本 <span class="num">{{ match.version }}</span>）的条款与这次提交一致，这次替换已确认建立新版本。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'recordConflict' && match" variant="err" title="编号对应的规则条款与这次提交不一致">
        <p>编号 <span class="num">{{ match.id }}</span> 的规则条款是（{{ giftTermsText(match) }}），与这次提交的内容不一致。</p>
      </NoticeBar>
      <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

      <p class="form__legend"><template v-if="data.isActive">替换会停用当前版本并建立启用的新版本 {{ data.version + 1 }}；</template><template v-else>替换会建立停用的新版本 {{ data.version + 1 }}，启用状态与当前版本相同；</template>带 * 的为必填项</p>
      <GiftRuleTermsFields
        :show-trigger="false"
        :trigger-label="triggerLabel"
        v-model:reward-gym-card-product-id="rewardGymCardProductId"
        v-model:reward-quantity="rewardQuantity"
        v-model:activation-policy="activationPolicy"
        :errors="errors"
        :frozen="busy || panel"
      />

      <div class="form__actions">
        <template v-if="panel">
          <template v-if="note === 'found' || note === 'created' || note === 'conflict' || note === 'recordConflict'">
            <button type="button" class="btn btn-primary" @click="openMatch">查看该版本</button>
            <button v-if="note === 'conflict' || note === 'recordConflict'" type="button" class="btn btn-secondary" @click="backToForm">返回修改</button>
            <RouterLink v-else class="btn btn-secondary" :to="GIFT_RULES_PATH">返回规则列表</RouterLink>
          </template>
          <template v-else>
            <button type="button" class="btn btn-primary" :disabled="busy" @click="verify">
              {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
            </button>
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="backToForm">返回修改</button>
          </template>
        </template>
        <template v-else>
          <RouterLink class="btn btn-secondary" :to="detailPath">取消</RouterLink>
          <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在替换…' : '替换出新版本' }}</button>
        </template>
      </div>
      <p class="footnote">
        只能替换最新版本；触发课包产品沿原规则不变。<template v-if="panel && note !== 'found' && note !== 'created'">返回修改后，再次点击「替换出新版本」是新的提交：若上一次实际已成功，服务端会给出「只能替换最新版本」的明确拒绝。</template>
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
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../../shared/api/types'
import { roleHome } from '../../../../shared/navigation'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import { GIFT_RULES_PATH, giftRuleDetailPath } from '../listQuery'
import {
  giftTermsText, isGiftRulePage, isGiftRuleView, malformedGiftRuleView, useGiftRulesApi,
  useProductDirectory, type GiftActivationPolicy, type GiftRuleRevisionInput, type GiftRuleView,
} from '../api'
import { normalizeGiftTerms, sameGiftTerms, type GiftRuleFormErrors } from '../validation'
import GiftRuleTermsFields from '../components/GiftRuleTermsFields.vue'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在核对；pending 核对后停在待核实面板。
 * 面板不提供「重新提交」；「返回修改」后再次点击「替换出新版本」是用户显式发起的新提交——
 * 若上一次实际已成功，这次会得到「只能替换最新版本」的明确拒绝，不会建出第二个新版本。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending'
/**
 * 待核实面板的核对说明：unchecked 还没有核对结果；failed 查询本身失败；
 * 按最新版本核对的三态：notFound 最新版本仍是原版本（上次替换没有发生）、found 出现条款一致的新版本
 * （无法区分是不是这次替换的）、conflict 出现条款不同的新版本；按编号核对的三态（编号来自服务端回填）：
 * created 一致确认已建立、recordMissing 编号不存在、recordConflict 编号对应的条款与这次提交不一致。
 */
type Note = 'unchecked' | 'notFound' | 'failed' | 'found' | 'conflict' | 'created' | 'recordMissing' | 'recordConflict'

/** 核对用的冻结输入：提交发出时记下规则编号、原版本号与规范化后的条款；服务端回填新版本编号时一并记下。 */
interface FrozenReplace {
  ruleId: EntityId
  triggerProductId: EntityId
  version: number
  input: GiftRuleRevisionInput
  recordId: string | null
}

const api = useGiftRulesApi()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

const ruleId = computed<EntityId | undefined>(() => {
  const param = route.params.ruleId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// 与详情页共用同一查询键：进来时命中缓存立即回填，替换成功后详情页读到新版本。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: computed(() => ['gift-rules', owner, 'detail', ruleId.value]),
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[3] as EntityId
    const view = await api.getGiftRule(id, signal)
    if (!isGiftRuleView(view)) throw malformedGiftRuleView()
    return view
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这条赠卡规则」。
  enabled: computed(() => ruleId.value !== undefined),
})

const notFound = computed(() => ruleId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)
const detailPath = computed(() => (ruleId.value ? giftRuleDetailPath(ruleId.value) : GIFT_RULES_PATH))

/** 产品名称从产品目录聚合；失败或未收录时降级显示编号。 */
const { products: directory } = useProductDirectory()
const triggerLabel = computed(() => {
  const view = data.value
  if (!view) return ''
  const entry = directory.value.get(view.triggerProductId)
  return entry ? `${entry.name}（编号 ${view.triggerProductId}）` : `编号 ${view.triggerProductId}`
})

const rewardGymCardProductId = ref<string | null>(null)
const rewardQuantity = ref('1')
const activationPolicy = ref<GiftActivationPolicy>('immediate')

/** 详情读回来后回填一次草稿，并记下基线：之后的改动才算「未提交内容」。 */
const baseline = ref<{ reward: string | null; quantity: string; policy: GiftActivationPolicy } | null>(null)
watch(data, view => {
  if (!view || baseline.value) return
  rewardGymCardProductId.value = view.rewardGymCardProductId
  rewardQuantity.value = String(view.rewardQuantity)
  activationPolicy.value = view.activationPolicy
  baseline.value = {
    reward: view.rewardGymCardProductId,
    quantity: String(view.rewardQuantity),
    policy: view.activationPolicy,
  }
})

const errors = reactive<GiftRuleFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 核对查到的规则视图：面板正文与「查看该版本」都用它。 */
const match = ref<GiftRuleView | null>(null)
/** 结果未知的这次提交的冻结输入；「返回修改」之前一直保留。 */
let frozenReplace: FrozenReplace | null = null

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(rewardGymCardProductId, () => { delete errors.rewardGymCardProductId })
watch(rewardQuantity, () => { delete errors.rewardQuantity })

async function submit(): Promise<void> {
  const view = data.value
  const id = ruleId.value
  if (!view || !id || busy.value || panel.value) return
  delete errors.rewardGymCardProductId
  delete errors.rewardQuantity
  formError.value = null
  const normalized = normalizeGiftTerms({
    rewardGymCardProductId: rewardGymCardProductId.value,
    rewardQuantity: rewardQuantity.value,
    activationPolicy: activationPolicy.value,
  })
  // 前端校验不通过时不发请求。
  if (!normalized.terms) {
    Object.assign(errors, normalized.errors)
    return
  }
  // 条款与当前版本一致：没有需要替换的改动，不发请求。
  if (sameGiftTerms(normalized.terms, view)) {
    formError.value = '条款与当前版本一致，没有需要替换的改动。'
    return
  }
  const current: FrozenReplace = {
    ruleId: id,
    triggerProductId: view.triggerProductId,
    version: view.version,
    input: normalized.terms,
    recordId: null,
  }
  frozenReplace = current
  phase.value = 'submitting'
  try {
    const result = await api.replaceGiftRule(id, current.input)
    // 2xx 但响应体不是规则对象：结果按未知处理，不写缓存、不跳转。
    if (!isGiftRuleView(result)) {
      enterPanel()
      return
    }
    confirmed(current, result)
  } catch (error) {
    // 接口适配之外抛出的异常同样按结果未知处理：停在待核实面板等用户核对，不自动重发。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      enterPanel()
      // 503 verify 且服务端回填了新版本编号：回填后走 verify() 自动核对一次，读取失败由它落「暂时无法查询」，
      // 用户可再查或返回修改。其他未知结果（网络错误、无编号的 5xx）停面板等用户点「再查一次」按最新版本核对。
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
    if (field === 'rewardGymCardProductId' || field === 'rewardQuantity' || field === 'activationPolicy') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况（不是最新版本、停售课包等 409）在表单顶部显示后端原句。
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

/** 「再查一次」的核对入口：有服务端回填编号时按编号核对，否则按课包的最新版本核对。 */
async function verify(): Promise<void> {
  const current = frozenReplace
  if (!current) return
  panel.value = true
  phase.value = 'verifying'
  try {
    if (current.recordId !== null) await verifyByRecordId(current)
    else await verifyByLatest(current)
  } catch {
    // 查询失败（网络、5xx、形状不对）：这次核对不算数，面板说明暂时无法查询。
    phase.value = 'pending'
    note.value = 'failed'
  }
}

/**
 * 按服务端回填的新版本编号重读详情，与冻结输入逐字段比对：一致按 created 确认新版本已建立并写详情缓存；
 * 编号不存在按 recordMissing 处理；条款不一致按 recordConflict 处理。查询失败时抛错，由调用方按 failed 处理。
 */
async function verifyByRecordId(current: FrozenReplace): Promise<void> {
  phase.value = 'verifying'
  let view: unknown
  try {
    view = await api.getGiftRule(current.recordId as EntityId)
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
  if (view.triggerProductId !== current.triggerProductId || !sameGiftTerms(current.input, view)) {
    phase.value = 'pending'
    note.value = 'recordConflict'
    return
  }
  // 编号来自这次提交的 503 verify 响应，读数又与提交一致：确认新版本已建立，读到的视图写进详情缓存。
  queryClient.setQueryData(['gift-rules', owner, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['gift-rules', owner] })
  phase.value = 'pending'
  note.value = 'created'
}

/**
 * 按课包查列表核对（没有回填编号时）：出现版本号更高且条款与提交一致的版本按 found 处理
 * （无法区分是不是这次替换的），最高版本仍是原版本按 notFound 处理（上次替换没有发生，可安全重新提交），
 * 出现更高版本但条款不同按 conflict 处理。查询失败时抛错，由调用方按 failed 处理。
 */
async function verifyByLatest(current: FrozenReplace): Promise<void> {
  const page = await api.listGiftRules({ page: 1, pageSize: 100, triggerProductId: current.triggerProductId })
  if (!isGiftRulePage(page)) throw malformedGiftRuleView()
  const latest = page.items.reduce<GiftRuleView | null>((best, item) => (best === null || item.version > best.version ? item : best), null)
  if (latest === null || latest.version <= current.version) {
    phase.value = 'pending'
    note.value = 'notFound'
    return
  }
  match.value = latest
  phase.value = 'pending'
  note.value = sameGiftTerms(current.input, latest) ? 'found' : 'conflict'
}

/** found / created / conflict 面板的「查看该版本」：进对应编号的详情页（面板期间的离开守卫放行这次跳转）。 */
function openMatch(): void {
  if (!match.value) return
  redirecting.value = true
  void router.push(giftRuleDetailPath(match.value.id))
}

/** 替换成功：写新编号的详情缓存、失效本账号的规则查询，替换地址栏进新版本详情页。 */
function confirmed(current: FrozenReplace, view: GiftRuleView): void {
  redirecting.value = true
  queryClient.setQueryData(['gift-rules', owner, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['gift-rules', owner] })
  phase.value = 'form'
  void router.replace(giftRuleDetailPath(view.id))
}

/** 表单里有未提交改动或停在待核实面板时，离开页面要先确认；替换成功跳新详情是本次操作的一部分，放行。 */
const dirty = computed(() => {
  const base = baseline.value
  if (!base) return false
  return rewardGymCardProductId.value !== base.reward
    || rewardQuantity.value !== base.quantity
    || activationPolicy.value !== base.policy
})
const redirecting = ref(false)
const { confirming: leaveConfirming, resolveLeave, message: leaveMessage } = useLeaveGuard(
  computed(() => !redirecting.value && (dirty.value || panel.value)),
  '替换条款还没有提交，离开后需要重新填写。',
)
</script>
