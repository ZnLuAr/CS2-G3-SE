<template>
  <div class="page">
    <!-- 「没有找到这个产品」时状态卡自己带返回动作，顶部链接让位 -->
    <RouterLink v-if="!notFound && phase !== 'saved'" class="back" :to="detailPath">返回产品详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这个产品" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载产品详情…" />
    <!-- 还没有资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !baseline"
      :title="forbidden ? '没有权限查看产品' : '产品详情加载失败'"
      :message="forbidden ? '产品管理只对管理员开放。' : loadFailureMessage(error)"
      :retryable="!forbidden"
      retry-label="重试"
      @retry="refetch()"
    >
      <template v-if="forbidden" #actions>
        <RouterLink class="btn btn-secondary" :to="roleHome.admin">返回首页</RouterLink>
      </template>
    </ErrorState>

    <!-- 保存成功的结果块：绿条 + 保存后的完整条款 + 去向按钮（FE-CARD-06 / FE-PKG-03 的「成功后展示保存结果」） -->
    <section v-else-if="phase === 'saved' && resultView" class="sheet result-block" aria-label="保存结果">
      <NoticeBar variant="ok" title="条款已保存">{{ resultView.name }}的条款已更新。</NoticeBar>
      <dl class="kv">
        <dt>产品名称</dt>
        <dd>{{ resultView.name }}</dd>
        <dt>价格</dt>
        <dd class="num">{{ resultView.price }}</dd>
        <dt>条款</dt>
        <dd>{{ productTermsText(resultView) }}</dd>
        <dt>销售状态</dt>
        <dd><span class="badge" :class="resultView.isSaleEnabled ? 'badge-ok' : 'badge-off'">{{ resultView.isSaleEnabled ? '销售中' : '已停售' }}</span></dd>
        <template v-if="'isGiftEnabled' in resultView">
          <dt>赠送状态</dt>
          <dd><span class="badge" :class="resultView.isGiftEnabled ? 'badge-ok' : 'badge-off'">{{ resultView.isGiftEnabled ? '可赠送' : '已停赠送' }}</span></dd>
        </template>
      </dl>
      <div class="form__actions">
        <RouterLink class="btn btn-primary" :to="detailPath">查看产品详情</RouterLink>
        <RouterLink class="btn btn-secondary" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>
      </div>
    </section>

    <template v-else-if="baseline">
      <!-- 已有资料后后台刷新失败：保留下方表单与草稿，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="产品详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <form class="sheet form" novalidate aria-label="修改条款" @submit.prevent="submit">
        <NoticeBar v-if="panel" variant="warn" title="保存结果待核实">
          <p>上次保存没有收到明确结果。核对只查询这个产品的详情，不会重复提交。</p>
          <p v-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
          <template v-else-if="note === 'mismatch'">
            <p v-for="line in diffLines" :key="line">{{ line }}</p>
          </template>
        </NoticeBar>
        <NoticeBar v-else-if="conflictEntries.length > 0" variant="err" title="保存前请先处理冲突">
          <p v-for="entry in conflictEntries" :key="entry.key">{{ entry.text }}</p>
          <template #actions>
            <button type="button" class="btn btn-secondary" @click="discardMine">放弃我的修改</button>
            <button type="button" class="btn btn-secondary" @click="saveMine">以我的修改保存</button>
          </template>
        </NoticeBar>
        <NoticeBar v-else-if="formError" variant="err">{{ formError }}</NoticeBar>

        <!-- 种类与编号只读：种类创建后不能修改（后端会拒绝带不同 kind 的修改请求） -->
        <div class="form__context">
          <span class="badge badge-muted">{{ contextLabel }}</span>
          <span>编号 <span class="num">{{ productId }}</span></span>
        </div>
        <p class="footnote">产品种类创建后不能修改；这里只编辑条款。</p>

        <p class="form__legend">带 * 的为必填项</p>
        <TermsFields
          v-if="shape === 'duration'"
          shape="duration"
          v-model:name="draft.name"
          v-model:price="draft.price"
          v-model:valid-days="draft.validDays"
          v-model:start-policy="draft.startPolicy"
          v-model:total-entries="unusedText"
          v-model:lesson-credits="unusedText"
          :errors="errors"
          :frozen="busy || panel"
        />
        <TermsFields
          v-else-if="shape === 'visit'"
          shape="visit"
          v-model:name="draft.name"
          v-model:price="draft.price"
          v-model:valid-days="unusedText"
          v-model:start-policy="draft.startPolicy"
          v-model:total-entries="draft.totalEntries"
          v-model:lesson-credits="unusedText"
          :errors="errors"
          :frozen="busy || panel"
        />
        <TermsFields
          v-else
          shape="lesson-package"
          v-model:name="draft.name"
          v-model:price="draft.price"
          v-model:valid-days="draft.packageValidDays"
          v-model:start-policy="draft.startPolicy"
          v-model:total-entries="unusedText"
          v-model:lesson-credits="draft.lessonCredits"
          :errors="errors"
          :frozen="busy || panel"
        />

        <div class="form__actions">
          <template v-if="panel">
            <!-- 还没核对过或核对失败都先补一次查询；已经有不一致结论时回到表单处理差异。面板期间不提供「重新保存」 -->
            <button v-if="note === 'unchecked' || note === 'failed'" type="button" class="btn btn-primary" :disabled="verifying" @click="verify">
              {{ verifying ? '正在查询…' : '再查一次' }}
            </button>
            <button v-if="note === 'unchecked' || note === 'failed'" type="button" class="btn btn-secondary" :disabled="verifying" @click="backToForm">返回修改</button>
            <button v-else type="button" class="btn btn-primary" @click="backToForm">返回修改</button>
            <RouterLink class="btn btn-secondary" :to="detailPath">返回产品详情</RouterLink>
          </template>
          <template v-else>
            <RouterLink class="btn btn-secondary" :to="detailPath">取消</RouterLink>
            <!-- 有未处理冲突时主按钮让位：保存禁用并降为次按钮样式，冲突条里的「以我的修改保存」才是显式提交 -->
            <button
              type="submit" class="btn" :class="conflictEntries.length > 0 ? 'btn-secondary' : 'btn-primary'"
              :disabled="busy || conflictEntries.length > 0"
            >{{ submitting ? '正在保存…' : verifying ? '正在核对…' : '保存修改' }}</button>
          </template>
        </div>
        <p v-if="panel" class="footnote">返回修改后再次保存，会按表单当前内容覆盖服务端条款。</p>
      </form>
    </template>

    <ConfirmDialog
      v-if="leaveConfirming"
      v-model:open="leaveConfirming"
      title="放弃已修改的内容？"
      :message="leaveMessage"
      confirm-label="放弃"
      cancel-label="继续修改"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { roleHome } from '../../../shared/navigation'
import {
  isGymCardProductView, isLessonPackageProductView, malformedProductView, productKindLabel,
  productTermsText, useProductsApi,
  type DurationGymCardInput, type GymCardProductView,
  type LessonPackageInput, type LessonPackageProductView, type StartPolicy, type ProductType, type VisitGymCardInput,
} from '../api'
import TermsFields from '../components/TermsFields.vue'
import { ADMIN_PRODUCTS_PATH, productDetailPath } from '../listQuery'
import {
  normalizeDurationInput, normalizeLessonPackageInput, normalizeVisitInput, type ProductFormErrors,
} from '../validation'
import { useLeaveGuard } from '../leaveGuard'

/**
 * 页面阶段：idle 可编辑（含被拒绝、核对不一致后返回）；saving 正在发 PUT；verifying 正在按编号重读详情核对；
 * pending 核对没有得出明确结论，停在待核实面板；saved 已保存，展示结果块。核对与「以我的修改保存」都不重发
 * 上一次的 PUT：面板「返回修改」后再次保存是用户显式发起的新提交，按表单当前内容覆盖服务端条款。
 */
type Phase = 'idle' | 'saving' | 'verifying' | 'pending' | 'saved'
/** 待核实面板的说明：unchecked 还没有核对结果；failed 查询本身失败；mismatch 读到的条款与提交的不一致。 */
type Note = 'unchecked' | 'failed' | 'mismatch'

/** 表单草稿：所有形状的字段都在这一个对象里，当前形状只渲染并提交其中几个键。 */
interface Draft {
  name: string
  price: string
  validDays: string
  startPolicy: StartPolicy
  totalEntries: string
  lessonCredits: string
  packageValidDays: string
}

type FieldKey = keyof Draft

/** 冲突记录：后台刷新发现某字段被他人改过、而用户也改了同一字段时记下两边值。 */
interface FieldConflict {
  server: string
  form: string
}

const EMPTY_DRAFT: Draft = {
  name: '', price: '', validDays: '', startPolicy: 'immediate', totalEntries: '', lessonCredits: '', packageValidDays: '',
}

/** 当前形状参与回填、跟随与冲突比对的字段键。 */
function activeKeys(shape: 'duration' | 'visit' | 'lesson-package'): FieldKey[] {
  if (shape === 'duration') return ['name', 'price', 'validDays', 'startPolicy']
  if (shape === 'visit') return ['name', 'price', 'totalEntries']
  return ['name', 'price', 'lessonCredits', 'packageValidDays']
}

const FIELD_LABELS: Record<FieldKey, string> = {
  name: '产品名称', price: '价格', validDays: '有效天数', startPolicy: '生效策略',
  totalEntries: '入场次数', lessonCredits: '课节数', packageValidDays: '有效天数',
}

/** 冲突与差异行里给用户看的值：生效策略用中文说法，课包有效天数留空说明是长期有效。 */
function displayValue(key: FieldKey, value: string): string {
  if (key === 'startPolicy') return value === 'append' ? '并入当前有效期' : '立即生效'
  if (key === 'packageValidDays' && value === '') return '留空（长期有效）'
  return value
}

const api = useProductsApi()
const route = useRoute()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

const productType = computed(() => (route.path.startsWith('/admin/products/lesson-package/') ? 'lesson-package' : 'gym-card'))
const productId = computed<EntityId | undefined>(() => {
  const param = route.params.productId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})
const detailPath = computed(() => (productId.value ? productDetailPath(productType.value, productId.value) : ADMIN_PRODUCTS_PATH))
const detailQueryKey = computed(() => ['products', owner, productType.value, 'detail', productId.value])

const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: detailQueryKey,
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[4] as EntityId
    if (queryKey[2] === 'lesson-package') {
      const view = await api.getLessonPackageProduct(id, signal)
      if (!isLessonPackageProductView(view)) throw malformedProductView()
      return view
    }
    const view = await api.getGymCardProduct(id, signal)
    if (!isGymCardProductView(view)) throw malformedProductView()
    return view
  },
  enabled: computed(() => productId.value !== undefined),
})

/** 表单形状由加载到的产品决定：健身房卡编辑路由同时承载期限卡与次卡，种类看视图里的 kind 字段。 */
const shape = computed<'duration' | 'visit' | 'lesson-package'>(() => {
  if (productType.value === 'lesson-package') return 'lesson-package'
  const view = data.value
  if (view && 'kind' in view) return view.kind === 'duration' ? 'duration' : 'visit'
  return 'duration'
})
/** 种类徽标文字；还没有资料时模板不会渲染这一块。 */
const contextLabel = computed(() => (baselineView.value ? productKindLabel(baselineView.value) : ''))

/** 保存期间产品被删除或不再可见：与「编号不合法、查询 404」一样按「没有找到这个产品」整页替换。 */
const deletedDuringSave = ref(false)
const notFound = computed(() => productId.value === undefined || deletedDuringSave.value
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))
const notFoundMessage = computed(() => (productId.value !== undefined
  ? '这个产品不存在或已停售（前台不可见），请从产品列表重新进入。'
  : '产品编号应是不以 0 开头的正整数，请从产品列表重新进入。'))
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)

/** 表单回填自哪份视图：详情查询的当前值；种类徽标与编号都取自它。 */
const baselineView = ref<GymCardProductView | LessonPackageProductView | null>(null)
/** 回填时的字段值基线：后台刷新时逐字段比较表单值与基线，决定跟随还是记冲突。 */
const baseline = ref<Draft | null>(null)
const draft = reactive<Draft>({ ...EMPTY_DRAFT })
const unusedText = ref('')

const errors = reactive<ProductFormErrors>({})
const formError = ref<string | null>(null)
const phase = ref<Phase>('idle')
const note = ref<Note>('unchecked')
const panel = ref(false)
const conflicts = ref<Partial<Record<FieldKey, FieldConflict>>>({})
/** 保存成功结果块里展示的视图（保存响应或核对读数）。 */
const resultView = ref<GymCardProductView | LessonPackageProductView | null>(null)
/** 结果未知的这次提交的冻结输入与目标产品；核对、差异行与缓存键都用它，换到另一条产品时清空。 */
interface FrozenSave {
  id: EntityId
  type: ProductType
  input: DurationGymCardInput | VisitGymCardInput | LessonPackageInput
}
let frozenSave: FrozenSave | null = null
/** 页面已卸载：卸载后才到的保存与核对结果不写界面（见 owns）。去同一条产品的详情页时路由仍带同一个编号，不会触发换产品的重置，靠这个标记认出来。 */
let disposed = false
onBeforeUnmount(() => { disposed = true })

const busy = computed(() => phase.value === 'saving' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'saving')
const verifying = computed(() => phase.value === 'verifying')

const conflictEntries = computed(() => Object.entries(conflicts.value).map(([key, conflict]) => ({
  key,
  text: `${FIELD_LABELS[key as FieldKey]}已被他人改为「${displayValue(key as FieldKey, conflict.server)}」，您改成了「${displayValue(key as FieldKey, conflict.form)}」。`,
})))

const diffLines = computed(() => Object.entries(conflicts.value).map(([key, conflict]) => (
  `${FIELD_LABELS[key as FieldKey]}：服务端当前「${displayValue(key as FieldKey, conflict.server)}」，您提交的是「${displayValue(key as FieldKey, conflict.form)}」。`
)))

/** 视图 → 表单草稿：两位小数价格原样放回，null 天数是空输入框。 */
function viewToDraft(view: GymCardProductView | LessonPackageProductView): Draft {
  if (isLessonPackageProductView(view)) {
    return { ...EMPTY_DRAFT, name: view.name, price: view.price, lessonCredits: String(view.lessonCredits), packageValidDays: view.validDays === null ? '' : String(view.validDays) }
  }
  if (view.kind === 'duration') {
    return { ...EMPTY_DRAFT, name: view.name, price: view.price, validDays: String(view.validDays), startPolicy: view.startPolicy }
  }
  return { ...EMPTY_DRAFT, name: view.name, price: view.price, totalEntries: String(view.totalEntries) }
}

function fill(view: GymCardProductView | LessonPackageProductView): void {
  baselineView.value = view
  baseline.value = viewToDraft(view)
  Object.assign(draft, baseline.value)
  conflicts.value = {}
}

/**
 * 详情数据变化时的字段级回填：载入后的第一次整体回填；之后后台刷新只对用户没改过的字段跟随服务端值，
 * 改过且服务端值也变了的字段记冲突（两边值都留在这条冲突里），改过但值恰好与服务端一致的只更新基线。
 * 结果块出现后不再跟进。待核实面板期间同样照常运行：核对读数写进缓存后，跟随与冲突在退出面板时已经就绪。
 */
watch(data, view => {
  if (!view || phase.value === 'saved') return
  if (!baseline.value) {
    fill(view)
    return
  }
  const next = viewToDraft(view)
  const found: Partial<Record<FieldKey, FieldConflict>> = {}
  for (const key of activeKeys(shape.value)) {
    const formValue = draft[key]
    const baseValue = baseline.value[key]
    const serverValue = next[key]
    if (formValue === baseValue) {
      if (formValue !== serverValue) setDraftValue(draft, key, serverValue)
    } else if (formValue !== serverValue) {
      found[key] = { server: serverValue, form: formValue }
    }
    setDraftValue(baseline.value, key, serverValue)
  }
  conflicts.value = found
}, { immediate: true })

// 用户改动了某个字段，这个字段上的行内错误就不再对应输入内容，先清掉；冲突条与表单顶部说明留到下次提交时更新。
watch(() => draft.name, () => { delete errors.name })
watch(() => draft.price, () => { delete errors.price })
watch(() => draft.validDays, () => { delete errors.validDays })
watch(() => draft.totalEntries, () => { delete errors.totalEntries })
watch(() => draft.lessonCredits, () => { delete errors.lessonCredits })
watch(() => draft.packageValidDays, () => { delete errors.validDays })

function clearErrors(): void {
  delete errors.name
  delete errors.price
  delete errors.validDays
  delete errors.totalEntries
  delete errors.lessonCredits
  formError.value = null
}

/** 当前草稿规范化：通过时返回条款输入，不通过时 errors 里有对应提示。 */
function normalize(): { input: DurationGymCardInput | VisitGymCardInput | LessonPackageInput | null; errors: ProductFormErrors } {
  if (shape.value === 'lesson-package') {
    return normalizeLessonPackageInput({ name: draft.name, price: draft.price, lessonCredits: draft.lessonCredits, validDays: draft.packageValidDays })
  }
  if (shape.value === 'duration') {
    return normalizeDurationInput({ name: draft.name, price: draft.price, validDays: draft.validDays, startPolicy: draft.startPolicy })
  }
  return normalizeVisitInput({ name: draft.name, price: draft.price, totalEntries: draft.totalEntries })
}

/** 把草稿的一个字段设为文本值；startPolicy 的合法值只有这两个字符串，在这里收窄回字面量类型。 */
function setDraftValue(target: Draft, key: FieldKey, value: string): void {
  if (key === 'startPolicy') target.startPolicy = value === 'append' ? 'append' : 'immediate'
  else (target as Record<Exclude<FieldKey, 'startPolicy'>, string>)[key] = value
}

/** 「放弃我的修改」：冲突字段恢复服务端值，冲突条清掉。 */
function discardMine(): void {
  for (const key of Object.keys(conflicts.value) as FieldKey[]) {
    setDraftValue(draft, key, conflicts.value[key]!.server)
  }
  conflicts.value = {}
}

/** 「以我的修改保存」：清掉冲突后按表单当前内容显式发起新提交。 */
function saveMine(): void {
  conflicts.value = {}
  void submit()
}

async function submit(): Promise<void> {
  if (busy.value || panel.value || !productId.value || !baseline.value) return
  clearErrors()
  const normalized = normalize()
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  const current: FrozenSave = { id: productId.value, type: productType.value, input: normalized.input }
  frozenSave = current
  phase.value = 'saving'
  try {
    const view = current.type === 'lesson-package'
      ? await api.updateLessonPackageProduct(current.id, current.input as LessonPackageInput)
      : await api.updateGymCardProduct(current.id, current.input as DurationGymCardInput | VisitGymCardInput)
    const valid = current.type === 'gym-card' ? isGymCardProductView(view) : isLessonPackageProductView(view)
    // 页面已卸载、或已换到另一条产品后结论才到：不写界面，只让这次保存的产品的详情缓存失效（下次进入时重新读取）。
    if (!owns(current)) {
      expireSave(current)
      return
    }
    if (!valid) {
      // 2xx 但响应体不是产品对象（空响应体、形状不对）：结果按未知处理，自动按编号重读核对一次。
      enterPanel()
      await verify()
      return
    }
    succeeded(current, view)
  } catch (error) {
    // 页面已卸载、或已换到另一条产品后结论才到：不写界面、不核对。服务器没有给出明确结论（结果未知）时修改可能已经提交，只让那条详情缓存失效。
    if (!owns(current)) {
      if (!(error instanceof ApiError) || isUnknownOutcome(error)) expireSave(current)
      return
    }
    // 接口适配之外抛出的异常同样按结果未知处理，不重发 PUT。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      enterPanel()
      // 服务端自己答出的 503 verify 带路径编号，自动核对一次；网络错误与无体的 5xx 停在面板等用户「再查一次」。
      if (error.payload.action === 'verify' && error.status !== 401) await verify()
      return
    }
    if (error.status === 404) {
      // 保存期间产品被删除（或不再可见）：整页换成「没有找到这个产品」。
      deletedDuringSave.value = true
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（422 / 403 等）：表单恢复可编辑，输入不动。 */
function rejected(error: ApiError): void {
  phase.value = 'idle'
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: string[] = []
  for (const field of fields) {
    if (field === 'name' || field === 'price' || field === 'validDays' || field === 'totalEntries' || field === 'lessonCredits') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

/** 进入待核实面板：只按编号重读详情，不提供「重新保存」。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
  conflicts.value = {}
}

/** 保存成功：按发起保存时的编号与类别写详情缓存、失效本账号的产品查询，进结果块展示保存后的条款。 */
function succeeded(current: FrozenSave, view: GymCardProductView | LessonPackageProductView): void {
  queryClient.setQueryData(['products', owner, current.type, 'detail', current.id], view)
  void queryClient.invalidateQueries({ queryKey: ['products', owner] })
  resultView.value = view
  phase.value = 'saved'
  panel.value = false
}

/** 退出待核实面板回到表单：核对读数已写进缓存，watch(data) 的跟随与冲突已经就绪。 */
function backToForm(): void {
  panel.value = false
  phase.value = 'idle'
  note.value = 'unchecked'
}

/**
 * 按编号重读详情核对（503 verify 后自动触发，或用户点「再查一次」）：读数与冻结输入逐字段比对——
 * 全部一致按成功处理（写缓存、进结果块）；不一致把差异字段记进 conflicts（面板逐行列出），核对读数
 * 同时写进详情缓存并失效列表，这样「返回修改」后表单的冲突提示条就是就绪的。核对失败停在面板。
 */
async function verify(): Promise<void> {
  const current = frozenSave
  if (!current || phase.value === 'verifying') return
  phase.value = 'verifying'
  try {
    const view = current.type === 'lesson-package'
      ? await api.getLessonPackageProduct(current.id)
      : await api.getGymCardProduct(current.id)
    // 读数返回时页面已卸载、或已换到另一条产品：不再跟进，只让那条产品的详情缓存失效。
    if (!owns(current)) {
      expireSave(current)
      return
    }
    const valid = current.type === 'gym-card' ? isGymCardProductView(view) : isLessonPackageProductView(view)
    if (!valid) {
      verifyFailed()
      return
    }
    const found = editMatches(current.input, view)
    if (found === null) {
      succeeded(current, view)
      return
    }
    // 逐字段比对，把不一致的字段记成冲突（面板差异行与退出面板后的冲突提示条共用这份数据）。
    conflicts.value = found
    note.value = 'mismatch'
    phase.value = 'pending'
    // 核对读数写进详情缓存，让「返回修改」后的跟随与冲突提示条直接可用；列表一并失效。
    queryClient.setQueryData(['products', owner, current.type, 'detail', current.id], view)
    void queryClient.invalidateQueries({ queryKey: ['products', owner] })
  } catch {
    // 核对失败时页面已卸载、或已换到另一条产品：同样不写界面，只让那条详情缓存失效。
    if (owns(current)) verifyFailed()
    else expireSave(current)
  }
}

function verifyFailed(): void {
  phase.value = 'pending'
  note.value = 'failed'
}

/**
 * 冻结输入与读到的视图逐字段比较：全部一致返回 null；有差异返回差异字段的冲突记录
 * （server 是读到的值，form 是提交的值，两种键都转成草稿的文本形式再比）。
 */
function editMatches(
  input: DurationGymCardInput | VisitGymCardInput | LessonPackageInput,
  view: GymCardProductView | LessonPackageProductView,
): Partial<Record<FieldKey, FieldConflict>> | null {
  const submitted = draftToSubmitted(input)
  const server = viewToDraft(view)
  const found: Partial<Record<FieldKey, FieldConflict>> = {}
  for (const key of activeKeys(shape.value)) {
    const sent = submitted[key]
    if (sent !== undefined && sent !== server[key]) found[key] = { server: server[key], form: sent }
  }
  return Object.keys(found).length === 0 ? null : found
}

/** 冻结输入 → 草稿键值（用于与核对读数逐字段比较）。 */
function draftToSubmitted(input: DurationGymCardInput | VisitGymCardInput | LessonPackageInput): Partial<Draft> {
  if ('kind' in input) {
    return input.kind === 'duration'
      ? { name: input.name, price: input.price, validDays: String(input.validDays), startPolicy: input.startPolicy }
      : { name: input.name, price: input.price, totalEntries: String(input.totalEntries) }
  }
  return {
    name: input.name, price: input.price, lessonCredits: String(input.lessonCredits),
    packageValidDays: input.validDays === null ? '' : String(input.validDays),
  }
}

/** 表单有未保存的修改或停在待核实面板时，离开页面要先确认；结果块出现后放行。 */
const dirty = computed(() => {
  if (!baseline.value) return false
  return activeKeys(shape.value).some(key => draft[key] !== baseline.value![key]) || panel.value
})
// 刷新与关闭标签页的拦截口径：有未保存的修改、保存中、核对中、待核实时拦，保存成功后不拦（口径同会员建档页）。
const { confirming: leaveConfirming, resolve: resolveLeave, resetDeparture } = useLeaveGuard(
  computed(() => phase.value !== 'saved' && dirty.value),
  computed(() => phase.value !== 'saved' && (dirty.value || busy.value)),
)

/** 离开确认的正文按修改是否已经发出区分：保存中、核对中、结果待核实都算已发出。 */
const DRAFT_LEAVE_MESSAGE = '条款还没有保存，返回后需要重新填写。'
const SENT_LEAVE_MESSAGE = '这次修改已经发出，离开后页面不再跟进保存结果；是否生效以产品详情显示的条款为准。'
const leaveMessage = computed(() => (phase.value === 'idle' ? DRAFT_LEAVE_MESSAGE : SENT_LEAVE_MESSAGE))

/** 页面仍拥有这次提交：没有卸载，也没有换到另一条产品（换产品会清掉 frozenSave）。 */
function owns(current: FrozenSave): boolean {
  return !disposed && frozenSave === current
}

/** 页面已不拥有这次提交时它的结论才到，或被丢下时还没有结论：修改可能已经提交，让这条产品的详情缓存失效，下次进入时重新读取。 */
function expireSave(current: FrozenSave): void {
  void queryClient.invalidateQueries({ queryKey: ['products', owner, current.type, 'detail', current.id] })
}

/** 换产品时上一条产品的提交还没有结论（请求在途，或停在待核实时）：先让它的详情缓存失效。 */
function expireIfUnresolved(): void {
  const current = frozenSave
  if (current && (busy.value || panel.value)) expireSave(current)
}

/**
 * 路由换到另一条产品的修改页（同一条路由记录，页面实例被复用，入口是浏览器历史的跳转菜单）：丢掉上一条产品的
 * 草稿、冲突、面板与提交记录，新产品的详情返回后由上面的 watch(data) 整体回填。在途的旧提交因 frozenSave 已清空，
 * 走「只让原产品的详情失效、不写界面」。上一条产品的提交还没得出结论时先让它的缓存失效（修改可能已经提交）。
 * departing 一并复位：用户确认的是换产品，这次导航成功后页面还在，新产品的草稿仍要刷新拦截。
 * 类别与编号一起看：健身卡与课包是两条路由记录，同一个页面组件在两边复用，只换类别不换编号时也要重置。
 * 用同步 watch：编号一变就重置，一定先于查询键切换后的回填，否则回填会被重置清掉。
 */
function reset(): void {
  expireIfUnresolved()
  frozenSave = null
  baselineView.value = null
  baseline.value = null
  Object.assign(draft, EMPTY_DRAFT)
  clearErrors()
  conflicts.value = {}
  resultView.value = null
  deletedDuringSave.value = false
  phase.value = 'idle'
  note.value = 'unchecked'
  panel.value = false
  resetDeparture()
}
watch([productType, productId], () => reset(), { flush: 'sync' })
</script>
