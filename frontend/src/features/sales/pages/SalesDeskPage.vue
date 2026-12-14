<template>
  <div class="page sales-desk">
    <!-- 左辅列（0.618）：所选摘要与待核实笔数这类数据性内容；右主列（1）是表单流 -->
    <aside class="sales-aside">
      <div class="sheet sales-box">
        <h2 class="section-title">所选摘要</h2>
        <dl class="kv">
          <dt>会员</dt>
          <dd>{{ memberId === '' ? '未选择' : memberLabel }}</dd>
          <dt>产品</dt>
          <dd>{{ chosen ? chosen.name : '未选择' }}</dd>
          <template v-if="chosen">
            <dt>条款</dt>
            <dd>{{ productTerms(chosen) }}</dd>
          </template>
          <dt>数量</dt>
          <dd class="num">1</dd>
          <dt>合计</dt>
          <dd class="num">{{ chosen ? `${chosen.price} 元` : '—' }}</dd>
          <dt>付款方式</dt>
          <dd>{{ method === null ? '未选择' : METHOD_LABELS[method] }}</dd>
        </dl>
      </div>
      <div class="sheet sales-box">
        <h2 class="section-title">待核实</h2>
        <p class="sales-box__line">当前待核实 {{ pendingCount }} 笔。</p>
        <p v-if="pendingCount > 0" class="sales-box__hint">离开本页后，顶部横幅可逐笔回到本页处理。</p>
      </div>
    </aside>

    <div class="sales-main">
      <!-- 待核实面板：上次提交结果未知（或进入页面时恢复了记录）时替代表单 -->
      <SalePendingPanel
        v-if="panel && record"
        :record="record"
        :note="note"
        :verifying="phase === 'verifying'"
        :retrying="phase === 'submitting'"
        @verify="verify"
        @retry="retry"
        @dismiss="dismiss"
      />

      <!-- 结果面板：提交成功或核实成功后展示订单、付款与产生的权益 -->
      <SaleResultPanel v-else-if="phase === 'result' && outcome" :outcome="outcome" @again="reset" />

      <!-- 表单流：按真实次序分三步，前一步选好后一步才出现；外层不是 form（选择会员的控件自带表单，不能嵌套） -->
      <div v-else class="sheet form sales-form" role="group" aria-label="销售办理">
        <NoticeBar v-if="formNotice" variant="err">{{ formNotice }}</NoticeBar>

        <section class="sales-step">
          <h2 class="section-title">1 · 选择会员</h2>
          <MemberPicker
            v-if="memberId === ''"
            :search-members="searchMembers"
            submit-label="选择会员"
            @select="selectMember"
          />
          <div v-else class="sales-member">
            <p class="sales-member__line">办理对象：<strong>{{ memberLabel }}</strong></p>
            <button type="button" class="btn btn-quiet" @click="changeMember">更换会员</button>
          </div>
        </section>

        <template v-if="memberId !== ''">
          <section class="sales-step">
            <h2 class="section-title">2 · 选择产品</h2>
            <div class="seg" role="group" aria-label="产品种类">
              <button
                v-for="option in PRODUCT_KIND_OPTIONS"
                :key="option.value"
                type="button"
                :aria-pressed="productKind === option.value"
                @click="productKind = option.value"
              >{{ option.label }}</button>
            </div>
            <LoadingState v-if="productsPending" message="正在加载候选产品…" />
            <ErrorState
              v-else-if="productsFailed"
              title="候选产品加载失败"
              :message="loadFailureMessage(productsError)"
              retryable
              retry-label="重试"
              @retry="productsRefetch()"
            />
            <EmptyState
              v-else-if="products !== undefined && products.items.length === 0"
              title="没有可售产品"
              message="这个种类下没有在售产品，暂不能办理销售。"
            />
            <fieldset v-else-if="products !== undefined" class="sales-products" aria-label="选择产品">
              <label v-for="product in products.items" :key="product.id" class="sales-products__item">
                <input
                  type="radio"
                  name="sales-product"
                  class="sales-products__radio"
                  :value="product.id"
                  :checked="selectedProductId === product.id"
                  @change="selectProduct(product.id)"
                />
                <span class="sales-products__name">{{ product.name }}</span>
                <span class="sales-products__terms">{{ productTerms(product) }}</span>
                <span class="sales-products__price num">{{ product.price }} 元</span>
              </label>
            </fieldset>
          </section>

          <template v-if="chosen">
            <section class="sales-step">
              <h2 class="section-title">3 · 金额与付款方式</h2>
              <!-- 金额就是所选产品的价格，由服务端计算，页面只展示 -->
              <dl class="kv sales-amount">
                <dt>金额</dt>
                <dd class="num">{{ chosen.price }} 元</dd>
              </dl>
              <div class="seg" role="group" aria-label="付款方式">
                <button
                  v-for="option in METHOD_OPTIONS"
                  :key="option.value"
                  type="button"
                  :aria-pressed="method === option.value"
                  @click="chooseMethod(option.value)"
                >{{ option.label }}</button>
              </div>
            </section>

            <div class="form__actions">
              <!-- 对话框打开期间页面主按钮降为次按钮，任一时刻可见的主按钮只有一个 -->
              <button
                type="button"
                class="btn sales-submit"
                :class="confirmingSale ? 'btn-secondary' : 'btn-primary'"
                :disabled="phase === 'submitting'"
                @click="openConfirm"
              >{{ phase === 'submitting' ? '正在销售…' : '确认销售' }}</button>
            </div>
          </template>
        </template>
      </div>
    </div>

    <!-- 销售确认：摘要列出会员、产品、单价、数量、合计与付款方式 -->
    <ConfirmDialog
      v-if="confirmingSale"
      v-model:open="confirmingSale"
      title="确认销售？"
      :message="confirmMessage"
      confirm-label="确认"
      cancel-label="再检查一下"
      @confirm="submit"
    />

    <!-- 离开确认：表单有未提交内容时询问 -->
    <ConfirmDialog
      v-if="confirmingLeave"
      v-model:open="confirmingLeave"
      title="放弃已填写的内容？"
      :message="leaveMessage"
      confirm-label="放弃"
      cancel-label="继续办理"
      danger
      @confirm="leaveDeparture"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import MemberPicker, { type MemberPickerOption } from '../../../shared/components/MemberPicker.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import type { EntityId, Page } from '../../../shared/api/types'
import { useLeaveGuard } from '../../../shared/leaveGuard'
import type { PendingCommand } from '../../../shared/pendingCommands'
import { newRequestId } from '../../../shared/requests'
import { isMemberView, useMemberApi } from '../../members/api'
import SalePendingPanel from '../components/SalePendingPanel.vue'
import SaleResultPanel from '../components/SaleResultPanel.vue'
import { useSalesApi } from '../api'
import { saleDeskInvalidateKeys } from '../query'
import { METHOD_LABELS, POLICY_LABELS } from '../types'
import type {
  GymCardProduct, GymCardSaleInput, GymCardSaleResult, LessonPackageProduct, LessonPackageSaleInput,
  LessonPackageSaleResult, PaymentMethod,
} from '../types'
import { isGymCardSaleInput, isGymCardSaleResult, isLessonPackageSaleInput, isLessonPackageSaleResult } from '../validation'

const STORAGE_ERROR = '浏览器存储不可用，无法记录本次销售的请求编号。请允许本站使用站点存储后刷新页面再试。'
const REQUEST_ID_CONFLICT = '请求编号已被其他操作使用，请重新提交。'
const SHAPE_ERROR = '核实的响应内容不符合预期，这条待核实记录已清除。请到订单查询确认这笔销售是否已经建立。'

const PRODUCT_KIND_OPTIONS: ReadonlyArray<{ value: 'gym-card' | 'lesson-package'; label: string }> = [
  { value: 'gym-card', label: '健身房卡' },
  { value: 'lesson-package', label: '私教课包' },
]
const METHOD_OPTIONS: ReadonlyArray<{ value: PaymentMethod; label: string }> = [
  { value: 'cash', label: '现金' },
  { value: 'card', label: '刷卡' },
  { value: 'transfer', label: '转账' },
]

/** 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按编号核实；result 已出结果。 */
type Phase = 'form' | 'submitting' | 'verifying' | 'result'
/** 待核实面板里的说明：unchecked 还没有核实结果，notFound 查到「未建立」，failed 查询本身失败。 */
type Note = 'unchecked' | 'notFound' | 'failed'
/** 提交与核实共用的结果形态：售卡或售课包二选一。 */
type SaleOutcome = GymCardSaleResult | LessonPackageSaleResult

/**
 * 销售办理页：前台与管理员先选会员、再从候选产品里单选，金额由服务端按产品计算，
 * 确认后提交。提交结果未知时进待核实面板，只按编号核实；「按原内容重试」复用同一编号与载荷。
 * 在途时换会员、换产品或改付款方式后，迟到的结果只做账号级收尾，不再写页面上的展示内容。
 */
const api = useSalesApi()
const memberApi = useMemberApi()
const queryClient = useQueryClient()
const { auth, pendingCommands } = useAppContext()

// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const memberId = ref<EntityId | ''>('')
const productKind = ref<'gym-card' | 'lesson-package'>('gym-card')
/** 已选产品的编号；换种类后旧选择对不上新列表，交给 watch 清掉。 */
const selectedProductId = ref<EntityId | ''>('')
const method = ref<PaymentMethod | null>(null)

const phase = ref<Phase>('form')
/** 是否处于待核实面板：上次提交结果未知（或进入页面时恢复了记录），主列换成待核实面板。 */
const panel = ref(false)
const note = ref<Note>('unchecked')
const outcome = ref<SaleOutcome | null>(null)
const formNotice = ref<string | null>(null)
/** 待核实的命令记录；发送前写入，定论（成功、未建立或编号被占用）后移除。 */
const record = ref<PendingCommand<GymCardSaleInput | LessonPackageSaleInput> | null>(null)
/** 页面当前显示的命令：换会员、换产品或改付款方式都会作废，迟到的结果只做账号级收尾。 */
const activeRequestId = ref<string | null>(null)
/** 页面已卸载：之后请求才回来时不动记录（见 confirmed）。 */
let unmounted = false
/** 用户已在离开确认里选「放弃」：之后的整页刷新不再拦。 */
const departing = ref(false)

/** 员工视角的会员名称；查不到时回落「会员 编号」。 */
const {
  data: memberData,
} = useQuery({
  queryKey: ['member', owner, memberId],
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[2] as string
    const view = await memberApi.getMember(id, signal)
    return isMemberView(view) ? view : null
  },
  enabled: computed(() => memberId.value !== ''),
})
const memberLabel = computed(() => memberData.value
  ? `${memberData.value.name}（编号 ${memberId.value}）`
  : `会员 ${memberId.value}`)

/** 候选产品：与产品管理共用键族（['products', 账号, 种类, 'list', 参数]），只在售的第一页，不翻页。 */
const PRODUCT_LIST_PARAMS = { page: 1, pageSize: 100, isActive: true }
const {
  data: products, isPending: productsPending, isError: productsFailed,
  error: productsError, refetch: productsRefetch,
} = useQuery({
  queryKey: computed(() => ['products', owner, productKind.value, 'list', PRODUCT_LIST_PARAMS]),
  queryFn: async ({ queryKey, signal }): Promise<Page<GymCardProduct | LessonPackageProduct>> => {
    const type = queryKey[2] as 'gym-card' | 'lesson-package'
    return type === 'gym-card' ? api.listGymCardProducts(signal) : api.listLessonPackageProducts(signal)
  },
})

/** 所选产品：当前种类的候选里按编号匹配；切换种类后为空。 */
const chosen = computed<GymCardProduct | LessonPackageProduct | null>(() => {
  const page = products.value
  if (!page || selectedProductId.value === '') return null
  return page.items.find(product => product.id === selectedProductId.value) ?? null
})

// 换产品种类后，旧选择不属于新列表，清掉；同时作废在途命令的展示权。
watch(productKind, () => {
  selectedProductId.value = ''
  activeRequestId.value = null
})

/** 候选产品的条款摘要：期限卡按天数与生效策略，次卡按次数，课包按课节数与有效期。 */
function productTerms(product: GymCardProduct | LessonPackageProduct): string {
  // 课包产品视图没有种类字段（合同里只有卡产品以 kind 判别）：按课包独有的 lessonCredits 先分出课包，再在卡产品内按 kind 收窄。
  if ('lessonCredits' in product) return `${product.lessonCredits} 节 · ${product.validDays === null ? '长期' : `有效期 ${product.validDays} 天`}`
  if (product.kind === 'duration') return `${product.validDays} 天 · ${POLICY_LABELS[product.startPolicy]}`
  return `共 ${product.totalEntries} 次`
}

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')

/** 确认对话框里的摘要：会员、产品、单价、数量 1、合计与付款方式一句列出。 */
const confirmingSale = ref(false)
const confirmMessage = computed(() => {
  const product = chosen.value
  if (product === null || memberId.value === '' || method.value === null) return ''
  return `为会员 ${memberLabel.value} 办理：${product.name}（${productTerms(product)}），`
    + `单价 ${product.price} 元，数量 1，合计 ${product.price} 元；付款方式：${METHOD_LABELS[method.value]}。`
})

function openConfirm(): void {
  if (memberId.value === '' || chosen.value === null || method.value === null || busy.value) return
  confirmingSale.value = true
}

/** 辅列的待核实笔数：本账号当前挂着的销售待核实记录数。 */
const pendingCount = computed(() => pendingCommands.listFor(owner)
  .filter(item => item.operation === 'sell_gym_card' || item.operation === 'sell_lesson_package').length)

// 进入页面时已有本账号的销售待核实记录（刷新、或从横幅进来）：收养最早的一条并自动核实一次。
// 自动核实只发查询，绝不重发提交；定论后若还有下一条，继续收养。
adoptNext()

/** 收养最早的一条销售待核实记录并自动核实；输入形状不符的记录按损坏处理直接清除。 */
function adoptNext(): void {
  const next = pendingCommands.listFor(owner)
    .find(item => item.operation === 'sell_gym_card' || item.operation === 'sell_lesson_package')
  if (!next) return
  const input = next.input
  if (!isGymCardSaleInput(input) && !isLessonPackageSaleInput(input)) {
    pendingCommands.remove(owner, next)
    formNotice.value = '发现一条无法识别的销售待核实记录，已清除。'
    adoptNext()
    return
  }
  record.value = { ...next, input: input as GymCardSaleInput | LessonPackageSaleInput }
  panel.value = true
  note.value = 'unchecked'
  void verify()
}

function selectMember(next: EntityId): void {
  memberId.value = next
  activeRequestId.value = null
  formNotice.value = null
}

function changeMember(): void {
  memberId.value = ''
  activeRequestId.value = null
  formNotice.value = null
}

function selectProduct(next: EntityId): void {
  selectedProductId.value = next
  activeRequestId.value = null
}

function chooseMethod(next: PaymentMethod): void {
  method.value = next
  activeRequestId.value = null
}

/** 组装并提交一次销售：确认对话框点「确认」后走到这里，先写待核实记录再发请求。 */
async function submit(): Promise<void> {
  const product = chosen.value
  if (memberId.value === '' || product === null || method.value === null || busy.value || record.value) return
  formNotice.value = null
  const input = productKind.value === 'gym-card'
    ? { memberId: memberId.value, gymCardProductId: product.id, method: method.value }
    : { memberId: memberId.value, lessonPackageProductId: product.id, method: method.value }
  const command: PendingCommand<GymCardSaleInput | LessonPackageSaleInput> = {
    requestId: newRequestId(),
    operation: productKind.value === 'gym-card' ? 'sell_gym_card' : 'sell_lesson_package',
    input, savedAt: new Date().toISOString(),
  }
  // 先存记录再发请求：存不下来就不发，避免结果未知时没有编号可查。
  try {
    pendingCommands.save(owner, command)
  } catch {
    formNotice.value = STORAGE_ERROR
    return
  }
  record.value = command
  activeRequestId.value = command.requestId
  phase.value = 'submitting'
  await send(command)
}

/** 待核实面板的「按原内容重试」：用户明确点击才发，复用记录里的编号与输入。 */
async function retry(): Promise<void> {
  const command = record.value
  if (!command || busy.value) return
  activeRequestId.value = command.requestId
  phase.value = 'submitting'
  await send(command)
}

/** 发一次提交：输入或响应形状不符按未知处理，明确拒绝恢复表单，结果未知转核实，成功进结果面板。 */
async function send(command: PendingCommand<GymCardSaleInput | LessonPackageSaleInput>): Promise<void> {
  let result: SaleOutcome | null
  try {
    result = await dispatch(command)
  } catch (error) {
    // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      // 结果未知：记录保留，只按编号核实；exit 时全局已跳到服务不可用页，记录留给下次进入再核实。
      if (error.payload.action === 'exit') {
        enterPanel()
        return
      }
      phase.value = 'form'
      await verify()
      return
    }
    if (error.status === 401) {
      // 登录失效由全局处理器回登录页，记录留给原账号重新登录后核实。
      enterPanel()
      return
    }
    rejected(error, command)
    return
  }
  // 2xx 但响应形状不符（或输入形状与操作名对不上）：不能带着它进结果面板，按未知处理进待核实面板。
  if (result === null) {
    enterPanel()
    return
  }
  confirmed(result, command)
}

/** 按操作名把命令发给对应的接口，进门先过形状：形状不符返回 null。 */
async function dispatch(command: PendingCommand<GymCardSaleInput | LessonPackageSaleInput>): Promise<SaleOutcome | null> {
  if (command.operation === 'sell_gym_card' && isGymCardSaleInput(command.input)) {
    const view = await api.sellGymCard(command.input, command.requestId)
    return isGymCardSaleResult(view) ? view : null
  }
  if (command.operation === 'sell_lesson_package' && isLessonPackageSaleInput(command.input)) {
    const view = await api.sellLessonPackage(command.input, command.requestId)
    return isLessonPackageSaleResult(view) ? view : null
  }
  return null
}

/** 明确被拒绝（422 / 403 / 404 / 409）：记录清除，表单恢复可编辑，已选内容保留并显示后端原句。 */
function rejected(error: ApiError, command: PendingCommand<GymCardSaleInput | LessonPackageSaleInput>): void {
  forgetRecord()
  // 拒绝可能是产品停售或会员档案变化导致的：候选列表与会员详情一并失效，重选前能看到新的数据。
  void queryClient.invalidateQueries({ queryKey: ['products', owner] })
  void queryClient.invalidateQueries({ queryKey: ['member', owner] })
  phase.value = 'form'
  panel.value = false
  // 拒绝提示按命令展示：在途换了会员、产品或付款方式后，后端原句不写进新的页面状态。
  if (!unmounted && activeRequestId.value === command.requestId) formNotice.value = error.payload.message
  activeRequestId.value = null
}

/** 进入待核实面板：复位阶段并停留在这里等用户核实。 */
function enterPanel(): void {
  phase.value = 'form'
  panel.value = true
  note.value = 'unchecked'
}

/** 按请求编号核实销售结果；只读，不重发提交。进入页面时的自动核实也走这里。 */
async function verify(): Promise<void> {
  const command = record.value
  if (!command || busy.value) return
  // 核实期间主列就是待核实面板，没有表单交互；对准这条命令，定论后才能写展示。
  activeRequestId.value = command.requestId
  panel.value = true
  phase.value = 'verifying'
  note.value = 'unchecked'
  let result: SaleOutcome | null
  try {
    result = await verifyRequest(command)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      // 这次提交未建立：记录保留，进未确认态，等用户稍后再查或按原内容重试。
      phase.value = 'form'
      if (!unmounted && activeRequestId.value === command.requestId) note.value = 'notFound'
      return
    }
    if (error instanceof ApiError && error.status === 409) {
      // 编号被别的操作占用：这份记录已无法核实，清掉后按新提交重新开始。
      forgetRecord()
      panel.value = false
      phase.value = 'form'
      if (!unmounted && activeRequestId.value === command.requestId) formNotice.value = REQUEST_ID_CONFLICT
      return
    }
    // 其余失败（网络错误、超时、5xx 或带 action 的 503）：记录保留，面板提示暂时无法查询，可稍后再查。
    // 读请求失败不使用响应里的空编号，也不改写待核实记录。
    phase.value = 'form'
    if (!unmounted && activeRequestId.value === command.requestId) note.value = 'failed'
    return
  }
  if (result === null) {
    // 2xx 但响应形状不符：按损坏记录处理，清除后回表单，让用户到订单查询确认。
    forgetRecord()
    panel.value = false
    phase.value = 'form'
    if (!unmounted && activeRequestId.value === command.requestId) formNotice.value = SHAPE_ERROR
    return
  }
  confirmed(result, command)
}

/** 按操作名核实对应的接口，进门先过形状：形状不符返回 null。 */
async function verifyRequest(command: PendingCommand<GymCardSaleInput | LessonPackageSaleInput>): Promise<SaleOutcome | null> {
  if (command.operation === 'sell_gym_card') {
    const view = await api.verifyGymCardSale(command.requestId)
    return isGymCardSaleResult(view) ? view : null
  }
  const view = await api.verifyLessonPackageSale(command.requestId)
  return isLessonPackageSaleResult(view) ? view : null
}

function confirmed(result: SaleOutcome, command: PendingCommand<GymCardSaleInput | LessonPackageSaleInput>): void {
  // 订单、权益与会员详情的缓存一并失效：回到订单查询、权益页与会员详情时看到这笔销售的结果。
  // invalidateQueries 的键不解包响应式引用，这里传当前值。
  for (const key of saleDeskInvalidateKeys(owner)) void queryClient.invalidateQueries({ queryKey: key })
  // 提交在途时离开了页面，请求在卸载后才成功：记录留给下次进入（沿建档页的定案）。
  if (unmounted) return
  forgetRecord()
  // 清空对准命令前先记下判断结果：页面仍显示这次命令时才写结果面板，
  // 在途换过会员、产品或付款方式后不写，页面停在表单。
  const stillOnCommand = activeRequestId.value === command.requestId
  activeRequestId.value = null
  phase.value = 'form'
  panel.value = false
  note.value = 'unchecked'
  if (stillOnCommand) {
    outcome.value = result
    phase.value = 'result'
  }
  // 定论一条后若还有别的销售待核实记录，接着收养处理。
  adoptNext()
}

function forgetRecord(): void {
  const current = record.value
  if (current) pendingCommands.remove(owner, { operation: current.operation, requestId: current.requestId })
  record.value = null
}

/** 待核实面板的「不再等待」：清除这条记录回表单，之后迟到的结果只做账号级收尾；若还有别的销售记录，继续收养。 */
function dismiss(): void {
  if (!record.value || busy.value) return
  forgetRecord()
  activeRequestId.value = null
  panel.value = false
  note.value = 'unchecked'
  phase.value = 'form'
  adoptNext()
}

/** 结果面板的「再办一笔」：回到空表单，下一次提交生成新的请求编号。 */
function reset(): void {
  outcome.value = null
  phase.value = 'form'
  memberId.value = ''
  selectedProductId.value = ''
  method.value = null
  activeRequestId.value = null
  formNotice.value = null
}

/** MemberPicker 的候选搜索：复用会员列表接口，按姓名关键字取前 10 条。 */
async function searchMembers(keyword: string): Promise<MemberPickerOption[]> {
  const page = await memberApi.listMembers({ page: 1, pageSize: 10, keyword })
  return page.items.filter(item => isMemberView(item))
}

// 离开确认：表单已选会员、产品或付款方式且还没提交时询问；提交在途、待核实与结果面板阶段直接离开。
const dirty = computed(() => record.value === null && !panel.value && phase.value === 'form'
  && (memberId.value !== '' || selectedProductId.value !== '' || method.value !== null))
const { confirming: confirmingLeave, resolveLeave, message: leaveMessage } = useLeaveGuard(
  dirty, '已选择的会员、产品或付款方式还没有提交销售，离开后需要重新选择。')

function leaveDeparture(): void {
  departing.value = true
  resolveLeave(true)
}

// 整页刷新或关闭标签页的拦截：判定与站内离开确认同源；用户已在离开确认里选「放弃」后不再拦。
function needsUnloadGuard(): boolean {
  return dirty.value && !departing.value
}

function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!needsUnloadGuard()) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))

onBeforeUnmount(() => {
  unmounted = true
  window.removeEventListener('beforeunload', handleBeforeUnload)
})
</script>
