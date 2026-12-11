<template>
  <div class="page">
    <RouterLink class="back" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>

    <form class="sheet form" novalidate aria-label="新建产品" @submit.prevent="submit">
      <NoticeBar v-if="panel && (note === 'unchecked' || note === 'notFound' || note === 'failed')" variant="warn" title="创建结果待核实">
        <p>上次提交没有收到明确结果，产品可能已经创建。核对只按名称查询列表，不会重复提交。</p>
        <p v-if="note === 'notFound'">刚刚查询过，还没有查到这个名称的产品。可以稍后再核对；要再建一条，先返回修改后重新提交。</p>
        <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'found' && match" variant="warn" title="查到一条名称与条款都一致的产品">
        <p>「{{ match.name }}」的条款与这次提交的内容一致。无法区分它是这次提交建立的，还是此前就有的同值记录；产品名称不唯一，同一名称可以再建。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'conflict' && match" variant="err" title="查到同名但条款不同的产品">
        <p>「{{ match.name }}」已存在（{{ productTermsText(match) }}），与这次提交的内容不一致，这次提交没有确认建立新产品。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'created' && match" variant="ok" title="产品已创建">
        <p>编号 {{ match.id }} 的产品条款与这次提交的内容一致，这次提交已确认建立产品。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'recordMissing'" variant="warn" title="没有查到上次提交对应编号的产品">
        <p>上次提交没有建立产品（也可能随后被删除）。可以稍后再核对；要再建一条，先返回修改后重新提交。</p>
      </NoticeBar>
      <NoticeBar v-else-if="panel && note === 'recordConflict' && match" variant="err" title="编号对应的产品条款与这次提交不一致">
        <p>编号 {{ match.id }} 的产品条款是（{{ productTermsText(match) }}），与这次提交的内容不一致。</p>
      </NoticeBar>
      <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

      <p class="form__legend">带 * 的为必填项</p>
      <ProductTypeSegment
        :model-value="type"
        :gym-card-kind="type === 'gym-card' ? kind : undefined"
        :frozen="busy || panel"
        @update:model-value="changeType"
        @update:gym-card-kind="changeKind"
      />
      <p v-if="switchHint" class="footnote">切换种类后，种类专属字段需要重新填写。</p>

      <TermsFields
        v-if="type === 'gym-card' && kind === 'duration'"
        shape="duration"
        v-model:name="name"
        v-model:price="price"
        v-model:valid-days="durationValidDays"
        v-model:start-policy="startPolicy"
        v-model:total-entries="unusedText"
        v-model:lesson-credits="unusedText"
        :errors="errors"
        :frozen="busy || panel"
      />
      <TermsFields
        v-else-if="type === 'gym-card'"
        shape="visit"
        v-model:name="name"
        v-model:price="price"
        v-model:valid-days="unusedText"
        v-model:start-policy="startPolicy"
        v-model:total-entries="totalEntries"
        v-model:lesson-credits="unusedText"
        :errors="errors"
        :frozen="busy || panel"
      />
      <TermsFields
        v-else
        shape="lesson-package"
        v-model:name="name"
        v-model:price="price"
        v-model:valid-days="packageValidDays"
        v-model:start-policy="startPolicy"
        v-model:total-entries="unusedText"
        v-model:lesson-credits="lessonCredits"
        :errors="errors"
        :frozen="busy || panel"
      />

      <div class="form__actions">
        <template v-if="panel">
          <template v-if="note === 'found' || note === 'created' || note === 'recordConflict'">
            <button type="button" class="btn btn-primary" @click="openMatch">查看该产品</button>
            <RouterLink v-if="note === 'found' || note === 'created'" class="btn btn-secondary" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>
            <button v-else type="button" class="btn btn-secondary" @click="backToForm">返回修改</button>
          </template>
          <template v-else-if="note === 'recordMissing'">
            <button type="button" class="btn btn-primary" :disabled="busy" @click="backToForm">返回修改</button>
            <button type="button" class="btn btn-secondary" :disabled="busy" @click="verify">
              {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
            </button>
          </template>
          <template v-else-if="note === 'conflict'">
            <button type="button" class="btn btn-primary" @click="openMatch">查看该产品</button>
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
          <RouterLink class="btn btn-secondary" :to="ADMIN_PRODUCTS_PATH">取消</RouterLink>
          <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在创建…' : '创建产品' }}</button>
        </template>
      </div>
      <p class="footnote">
        创建后产品默认为销售中；期限卡同时默认可赠送。<template v-if="panel && note !== 'found' && note !== 'created'">返回修改后，再次点击「创建产品」会提交一条新的产品记录，不会复用上一次提交。</template>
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
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../shared/api/errors'
import { ADMIN_PRODUCTS_PATH, productDetailPath } from '../listQuery'
import type {
  DurationGymCardInput, GymCardProductView, LessonPackageInput, LessonPackageProductView,
  ProductType, StartPolicy, VisitGymCardInput,
} from '../api'
import {
  isGymCardProductPage, isGymCardProductView, isLessonPackageProductPage,
  isLessonPackageProductView, productTermsText, useProductsApi,
} from '../api'
import ProductTypeSegment from '../components/ProductTypeSegment.vue'
import TermsFields from '../components/TermsFields.vue'
import {
  normalizeDurationInput, normalizeLessonPackageInput, normalizeVisitInput,
  sameDurationTerms, sameLessonPackageTerms, sameVisitTerms, type ProductFormErrors,
} from '../validation'
import { useLeaveGuard } from '../leaveGuard'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按名称查列表核对；pending 核对后停在待核实面板。
 * 面板不提供「重新提交」：产品名称没有唯一约束，同值重发会建出第二条记录；「返回修改」后再次点击
 * 「创建产品」是用户显式发起的新提交。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending'
/**
 * 待核实面板的核对说明：unchecked 还没有核对结果；failed 查询本身失败；
 * 按名称核对的三态（无法区分记录是不是这次提交建立的）：notFound 没有查到、found 名称与条款都一致、
 * conflict 同名但条款不同；按编号核对的三态（编号来自服务端回填，能确定对应关系）：created 一致确认已创建、
 * recordMissing 编号不存在（上次提交没有建立）、recordConflict 编号对应的产品条款与这次提交不一致。
 */
type Note = 'unchecked' | 'notFound' | 'failed' | 'found' | 'conflict' | 'created' | 'recordMissing' | 'recordConflict'

/** 核对用的冻结输入：提交发出时记下类别与规范化后的条款；服务端以 503 verify 回填新产品编号时一并记下。 */
interface FrozenCreate {
  type: ProductType
  input: DurationGymCardInput | VisitGymCardInput | LessonPackageInput
  recordId: string | null
}

const api = useProductsApi()
const route = useRoute()
const router = useRouter()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

// 新建页从列表页带来的 type 查询参数决定初始分段；之后本页不再读写地址栏。
const type = ref<ProductType>(route.query.type === 'lesson-package' ? 'lesson-package' : 'gym-card')
const kind = ref<'duration' | 'visit'>('duration')

const name = ref('')
const price = ref('')
const durationValidDays = ref('')
const startPolicy = ref<StartPolicy>('immediate')
const totalEntries = ref('')
const lessonCredits = ref('')
const packageValidDays = ref('')
/** 传给当前形状不渲染的字段的空占位：TermsFields 按 shape 只渲染自己的字段，这个绑定不会被写。 */
const unusedText = ref('')

const errors = reactive<ProductFormErrors>({})
const switchHint = ref(false)
const formError = ref<string | null>(null)
const phase = ref<Phase>('form')
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 按名称核对查到的记录，或按编号核对重读到的产品视图：面板正文与「查看该产品」都用它。 */
const match = ref<GymCardProductView | LessonPackageProductView | null>(null)
/** 结果未知的这次提交的冻结输入；「返回修改」之前一直保留，核对与「查看该产品」都用它。 */
let frozenCreate: FrozenCreate | null = null

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(name, () => { delete errors.name })
watch(price, () => { delete errors.price })
watch(durationValidDays, () => { delete errors.validDays })
watch(totalEntries, () => { delete errors.totalEntries })
watch(lessonCredits, () => { delete errors.lessonCredits })
watch(packageValidDays, () => { delete errors.validDays })

function clearErrors(): void {
  delete errors.name
  delete errors.price
  delete errors.validDays
  delete errors.totalEntries
  delete errors.lessonCredits
  formError.value = null
}

/** 切换类别：名称与价格保留（三类产品共有），种类专属字段清空并提示一句。 */
function changeType(value: ProductType): void {
  if (value === type.value) return
  type.value = value
  clearTypeSpecificFields()
}

/** 切换健身卡内的种类：同样清空种类专属字段。 */
function changeKind(value: 'duration' | 'visit'): void {
  if (value === kind.value) return
  kind.value = value
  clearTypeSpecificFields()
}

function clearTypeSpecificFields(): void {
  durationValidDays.value = ''
  startPolicy.value = 'immediate'
  totalEntries.value = ''
  lessonCredits.value = ''
  packageValidDays.value = ''
  delete errors.validDays
  delete errors.totalEntries
  delete errors.lessonCredits
  switchHint.value = true
}

/** 当前形状的草稿规范化：通过时返回条款输入，不通过时 errors 里有对应提示。 */
function normalize(): { input: DurationGymCardInput | VisitGymCardInput | LessonPackageInput | null; errors: ProductFormErrors } {
  if (type.value === 'lesson-package') {
    return normalizeLessonPackageInput({ name: name.value, price: price.value, lessonCredits: lessonCredits.value, validDays: packageValidDays.value })
  }
  if (kind.value === 'duration') {
    return normalizeDurationInput({ name: name.value, price: price.value, validDays: durationValidDays.value, startPolicy: startPolicy.value })
  }
  return normalizeVisitInput({ name: name.value, price: price.value, totalEntries: totalEntries.value })
}

async function submit(): Promise<void> {
  if (busy.value || panel.value) return
  clearErrors()
  switchHint.value = false
  const normalized = normalize()
  // 前端校验不通过时不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  const current: FrozenCreate = { type: type.value, input: normalized.input, recordId: null }
  frozenCreate = current
  phase.value = 'submitting'
  try {
    const view = current.type === 'gym-card'
      ? await api.createGymCardProduct(current.input as DurationGymCardInput | VisitGymCardInput)
      : await api.createLessonPackageProduct(current.input as LessonPackageInput)
    // 2xx 但响应体不是产品对象（空响应体、形状不对）：结果按未知处理，不写缓存、不跳转。
    const valid = current.type === 'gym-card' ? isGymCardProductView(view) : isLessonPackageProductView(view)
    if (!valid) {
      // 没有服务端回填的编号可依据：停面板等用户点「再查一次」按名称核对。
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
      // 503 verify 且服务端回填了新产品编号：回填后走已有的 verify() 自动核对一次；它自带失败处理，
      // 读取失败落到面板的 failed 说明，异常不会从 submit() 抛出把页面困在「正在查询…」。
      // 其他未知结果（网络错误、无编号的 5xx）停面板等用户点「再查一次」按名称核对。
      // 401 与 action=exit 已由全局处理器接手跳转，不再发核对请求。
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
    if (field === 'name' || field === 'price' || field === 'validDays' || field === 'totalEntries' || field === 'lessonCredits') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

/** 进入待核实面板：表单冻结为提交值，只提供按名称核对，不提供重发。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
  match.value = null
  // 结果未知时产品可能已经建立：让本账号的产品列表缓存过期，之后离开页面回到列表时会重新读取，
  // 离开确认的正文让用户「到产品列表核对」时看得到这条产品。
  void queryClient.invalidateQueries({ queryKey: ['products', owner] })
}

/** 「返回修改」：退出面板，表单恢复可编辑，内容保留。 */
function backToForm(): void {
  panel.value = false
  phase.value = 'form'
  match.value = null
}

/**
 * 「再查一次」的核对入口：冻结输入带有服务端回填的编号时按编号重读详情（编号能确定与这次提交的对应关系），
 * 否则按冻结输入的名称查列表核对。核对只查询不提交，不会重复创建。
 */
async function verify(): Promise<void> {
  const current = frozenCreate
  if (!current) return
  panel.value = true
  phase.value = 'verifying'
  try {
    if (current.recordId !== null) await verifyByRecordId(current)
    else await verifyByName(current)
  } catch {
    // 查询失败（网络、5xx、形状不对）：这次核对不算数，面板说明暂时无法查询。
    phase.value = 'pending'
    note.value = 'failed'
  }
}

/**
 * 按服务端回填的新产品编号重读详情，与冻结输入逐字段比对：一致按 created 确认产品已创建并写入详情缓存；
 * 编号对应的产品不存在按 recordMissing 处理（上次提交没有建立产品，也可能随后被删除）；
 * 条款不一致按 recordConflict 处理。查询本身失败时抛错，由调用方按 failed 处理。
 */
async function verifyByRecordId(current: FrozenCreate): Promise<void> {
  const recordId = current.recordId as string
  phase.value = 'verifying'
  let view: GymCardProductView | LessonPackageProductView
  try {
    view = current.type === 'gym-card'
      ? await api.getGymCardProduct(recordId)
      : await api.getLessonPackageProduct(recordId)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      phase.value = 'pending'
      note.value = 'recordMissing'
      return
    }
    throw error
  }
  const valid = current.type === 'gym-card' ? isGymCardProductView(view) : isLessonPackageProductView(view)
  if (!valid) throw new Error('详情响应的形状不对')
  match.value = view
  if (!termsMatch(current, view)) {
    phase.value = 'pending'
    note.value = 'recordConflict'
    return
  }
  // 编号来自这次提交的 503 verify 响应，读数又与提交一致：确认产品已创建，读到的视图写进详情缓存。
  queryClient.setQueryData(['products', owner, current.type, 'detail', recordId], view)
  void queryClient.invalidateQueries({ queryKey: ['products', owner] })
  phase.value = 'pending'
  note.value = 'created'
}

/**
 * 按冻结输入的名称查列表核对：keyword=名称、pageSize=100 翻完全部页，找名称全等的第一条——
 * 条款也一致按 found 处理（无法区分是不是这次提交建立的），只有同名条款不同按 conflict 处理，
 * 都没有按 notFound 处理。查询本身失败时抛错，由调用方按 failed 处理。
 */
async function verifyByName(current: FrozenCreate): Promise<void> {
  const matched = await findByName(current)
  if (matched === null) {
    phase.value = 'pending'
    note.value = 'notFound'
    return
  }
  match.value = matched
  phase.value = 'pending'
  note.value = termsMatch(current, matched) ? 'found' : 'conflict'
}

const VERIFY_PAGE_SIZE = 100

/** 翻完全部页找名称全等的第一条；没有查到返回 null，查询失败或响应形状不对抛错。 */
async function findByName(current: FrozenCreate): Promise<GymCardProductView | LessonPackageProductView | null> {
  const keyword = current.input.name
  let page = 1
  for (;;) {
    const result = current.type === 'gym-card'
      ? await api.listGymCardProducts({ page, pageSize: VERIFY_PAGE_SIZE, keyword })
      : await api.listLessonPackageProducts({ page, pageSize: VERIFY_PAGE_SIZE, keyword })
    // 列表响应整页过守卫：分页字段与元素形状逐一校验，元素守卫在 Page 守卫内部完成。
    const valid = current.type === 'gym-card'
      ? isGymCardProductPage(result)
      : isLessonPackageProductPage(result)
    if (!valid) throw new Error('列表响应的形状不对')
    const hit = result.items.find(item => item.name === keyword)
    if (hit) return hit
    const totalPages = Math.max(1, Math.ceil(result.total / VERIFY_PAGE_SIZE))
    if (page >= totalPages) return null
    page += 1
  }
}

/** 查到的记录与冻结输入的条款是否完全一致（名称已全等，再比种类与其余条款字段）。 */
function termsMatch(current: FrozenCreate, item: GymCardProductView | LessonPackageProductView): boolean {
  if (current.type === 'lesson-package') {
    return isLessonPackageProductView(item) && sameLessonPackageTerms(current.input as LessonPackageInput, item)
  }
  const input = current.input as DurationGymCardInput | VisitGymCardInput
  if (!isGymCardProductView(item)) return false
  if (input.kind === 'duration') return item.kind === 'duration' && sameDurationTerms(input, item)
  return item.kind === 'visit' && sameVisitTerms(input, item)
}

/** found / created / conflict 面板的「查看该产品」：进对应编号的详情页（面板期间的离开守卫放行这次跳转）。 */
function openMatch(): void {
  if (!match.value || !frozenCreate) return
  redirecting.value = true
  void router.push(productDetailPath(frozenCreate.type, match.value.id))
}

/** 创建成功：写详情缓存、失效本账号的全部产品查询，替换地址栏进详情页。 */
function confirmed(current: FrozenCreate, view: GymCardProductView | LessonPackageProductView): void {
  queryClient.setQueryData(['products', owner, current.type, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['products', owner] })
  // 提交在途时用户确认离开，请求在页面卸载后才成功：产品已经建立，详情缓存已写、列表已失效；
  // 用户已确认离开，这里不再跳转。
  if (unmounted) return
  redirecting.value = true
  phase.value = 'form'
  void router.replace(productDetailPath(current.type, view.id))
}

/** 表单里有未提交内容或停在待核实面板时，离开页面要先确认；创建成功跳详情是本次操作的一部分，放行。 */
const dirty = computed(() => [name, price, durationValidDays, totalEntries, lessonCredits, packageValidDays]
  .some(field => field.value.trim() !== ''))
const redirecting = ref(false)
// 刷新与关闭标签页的拦截口径：有未提交内容、提交中、核对中、结果待核实时拦（口径同会员建档页）。
const { confirming: leaveConfirming, resolve: resolveLeave } = useLeaveGuard(
  computed(() => !redirecting.value && (dirty.value || panel.value)),
  computed(() => dirty.value || busy.value || panel.value),
)

/** 页面已卸载：提交在途时用户确认离开后请求才成功，这时只写缓存，不跳转（见 confirmed）。 */
let unmounted = false
onBeforeUnmount(() => { unmounted = true })

/** 离开确认的正文按创建请求是否已经发出区分：提交中、核对中、结果待核实都算已发出。 */
const DRAFT_LEAVE_MESSAGE = '产品名称和条款还没有提交，离开后需要重新填写。'
const SENT_LEAVE_MESSAGE = '创建请求已经发出，离开后页面不再跟进创建结果；产品可能已经建立，再次建档前先到产品列表核对。'
const leaveMessage = computed(() => (phase.value === 'form' ? DRAFT_LEAVE_MESSAGE : SENT_LEAVE_MESSAGE))
</script>
