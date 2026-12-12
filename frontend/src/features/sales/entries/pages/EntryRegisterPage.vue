<template>
  <div class="page">
    <!-- 未定位会员：左栏选会员，右栏提示；地址栏 ?memberId= 或会员详情页链接可直接进入 -->
    <div v-if="memberId === ''" class="entitlements-layout">
      <div class="sheet entitlements-picker">
        <h2 class="entitlements-picker__title">选择会员</h2>
        <p class="entitlements-picker__hint">按编号直接定位，或按姓名关键字搜索后选择。</p>
        <MemberPicker :search-members="searchMembers" submit-label="定位会员" @select="selectMember" />
      </div>
      <EmptyState title="先选择会员" message="选择会员后核实今日入场与可用来源。" />
    </div>
    <template v-else>
      <div class="sheet entitlements-context">
        <span>会员：<strong>{{ memberLabel }}</strong></span>
        <button type="button" class="btn btn-quiet" @click="changeMember">更换会员</button>
      </div>
      <!-- 会员详情查询失败：资格、今日记录与候选来源先不渲染，处理完加载失败再继续。 -->
      <ErrorState
        v-if="memberFailed"
        :title="memberNotFound ? '没有找到这名会员' : '会员资料加载失败'"
        :message="memberNotFound ? '这名会员的档案不存在，或当前账号无法查看。' : loadFailureMessage(memberError)"
        :retryable="!memberNotFound"
        retry-label="重试"
        @retry="memberRefetch()"
      />
      <div v-else class="entitlements-layout">
        <!-- 左（0.618）：会员与资格；右（1）：今日记录与来源登记 -->
        <div class="sheet entry-side">
          <h2 class="entry-side__title">会员与资格</h2>
          <LoadingState v-if="membershipPending" message="正在查询健身资格…" />
          <ErrorState
            v-else-if="membershipFailed"
            title="资格查询失败"
            :message="loadFailureMessage(membershipError)"
            retryable
            retry-label="重试"
            @retry="membershipRefetch()"
          />
          <p v-else-if="membership" class="entry-side__summary">
            {{ membership.isMember
              ? `健身资格：生效中（可用来源 ${membership.eligibleCardIds.length} 张）`
              : '健身资格：无（没有可作为入场来源的健身卡）' }}
          </p>
          <RouterLink class="entry-side__link" :to="cardsLink">查看该会员的健身卡</RouterLink>
        </div>
        <div class="entry-main">
          <LoadingState v-if="todayPending" message="正在查询今日入场…" />
          <ErrorState
            v-else-if="todayFailed"
            title="今日入场查询失败"
            :message="loadFailureMessage(todayError)"
            retryable
            retry-label="重试"
            @retry="todayRefetch()"
          />
          <template v-else-if="today !== undefined">
            <!-- 结果待核实面板：只读核实，期间不提供「登记入场」 -->
            <div v-if="panel" class="sheet entry-pending">
              <p class="entry-pending__title">入场登记结果待核实</p>
              <p class="entry-pending__message">{{ pendingMessage }}</p>
              <p v-if="note === 'failed'" class="notice notice--err">暂时无法核实，请稍后再查。</p>
              <button
                type="button"
                class="btn btn-primary entry-pending__verify"
                :disabled="busy"
                @click="verify"
              >
                {{ phase === 'verifying' ? '正在核实…' : '按请求编号核实' }}
              </button>
            </div>
            <EntryOutcomeCard v-else-if="result" :title="resultTitle" :view="result" :source-name="sourceNameFor(result)">
              <p class="entry-outcome__hint">{{ resultTitle === '找到入场记录' ? '这条记录来自按请求编号的核实结果。' : '本次登记已按这个来源建立；同日再次登记返回这条记录，不再扣次。' }}</p>
            </EntryOutcomeCard>
            <EntryOutcomeCard v-else-if="today !== null" title="今日已入场" :view="today" :source-name="sourceNameFor(today)">
              <p class="entry-outcome__hint">同日重复登记返回这条首次记录，不再扣次。</p>
            </EntryOutcomeCard>
            <template v-else>
              <p v-if="formNotice" class="notice notice--err">{{ formNotice }}</p>
              <LoadingState v-if="cardsPending" message="正在加载可用来源…" />
              <ErrorState
                v-else-if="cardsFailed"
                title="可用来源加载失败"
                :message="loadFailureMessage(cardsError)"
                retryable
                retry-label="重试"
                @retry="cardsRefetch()"
              />
              <template v-else-if="cards">
                <ErrorState
                  v-if="membershipFailed"
                  title="资格查询失败"
                  message="可用来源按资格筛选，请先重试资格查询。"
                  retryable
                  retry-label="重试"
                  @retry="membershipRefetch()"
                />
                <EmptyState
                  v-else-if="options.length === 0"
                  title="今天没有可用的入场来源"
                  message="该会员没有可作为入场来源的生效健身卡。"
                />
                <template v-else>
                  <EntrySourcePicker v-model="selectedKey" :options="options" :disabled="busy" />
                  <!-- 一页至多一个可见的主按钮：选好来源前「登记入场」保持禁用。 -->
                  <button
                    type="button"
                    class="btn btn-primary entry-submit__btn"
                    :disabled="busy || selectedKey === ''"
                    @click="submit"
                  >
                    {{ phase === 'submitting' ? '正在登记…' : '登记入场' }}
                  </button>
                </template>
                <!-- 预约单元的查询接口合入前，当日预约来源保持占位说明。 -->
                <p class="entry-bookings__hint">当日预约来源需要预约查询接口（相关功能未实现），暂不能选择。</p>
              </template>
            </template>
          </template>
        </div>
      </div>
    </template>
    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      title="放弃已填写的内容？"
      :message="leaveMessage"
      confirm-label="放弃"
      cancel-label="继续选择"
      danger
      @confirm="resolveLeave(true)"
    />
    <p class="footnote">时间按浏览器时区显示。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import MemberPicker, { type MemberPickerOption } from '../../../../shared/components/MemberPicker.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../../shared/api/types'
import { formatDate } from '../../../../shared/format'
import { useLeaveGuard } from '../../../../shared/leaveGuard'
import type { PendingCommand } from '../../../../shared/pendingCommands'
import { newRequestId } from '../../../../shared/requests'
import { isMemberView, useMemberApi } from '../../../members/api'
import {
  invalidEntitlementResponse, isGymCardPage, isGymMembershipView, useEntitlementApi,
  type GymCardListParams, type GymCardView,
} from '../../../products/entitlements/api'
import { invalidEntryResponse, isEntryView, useEntryApi, type EntryInput, type EntrySourceInput, type EntryView } from '../api'
import { isEntryInput } from '../validation'
import EntrySourcePicker, { type EntrySourceOption } from '../components/EntrySourcePicker.vue'
import EntryOutcomeCard from '../components/EntryOutcomeCard.vue'

const STORAGE_ERROR = '浏览器存储不可用，无法记录本次登记的请求编号。请允许本站使用站点存储后刷新页面再试。'
const REQUEST_ID_CONFLICT = '请求编号已被其他操作使用，请重新提交。'

/** 页面阶段：idle 就绪；submitting 正在发 POST；verifying 正在按编号核实。submitting 期间右栏是禁用的登记表单，verifying 期间是待核实面板；两个阶段都没有可点的「登记入场」。 */
type Phase = 'idle' | 'submitting' | 'verifying'

/**
 * 入场登记页：前台与管理员先定位会员（MemberPicker 或地址栏 `memberId`），
 * 再核实今日记录与可用来源；同日已有记录时只展示首次记录，不再提供登记表单。
 * 提交结果未知时只读核实（按请求编号），定论前不提供会重发同一次提交的按钮。
 */
const entryApi = useEntryApi()
const entitlementApi = useEntitlementApi()
const memberApi = useMemberApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth, pendingCommands } = useAppContext()
const actor = auth.actor
// 查询键带上当前账号：切换账号会卸载本页并清空缓存。
const owner = computed(() => actor?.accountId ?? 'anonymous')

/** 地址栏里的会员编号；无效值静默回落为未选择。 */
const memberId = computed<EntityId | ''>(() => {
  const raw = route.query.memberId
  const value = Array.isArray(raw) ? raw[0] : raw
  return typeof value === 'string' && isEntityId(value) ? value : ''
})

// 员工视角的会员名称：上下文条用；查不到时回落「会员 编号」。
const {
  data: memberData, isError: memberFailed, error: memberError, refetch: memberRefetch,
} = useQuery({
  queryKey: ['member', owner, memberId],
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[2] as string
    const view = await memberApi.getMember(id, signal)
    return isMemberView(view) ? view : null
  },
  enabled: computed(() => memberId.value !== ''),
})
const memberLabel = computed(() => (memberData.value ? `${memberData.value.name}（编号 ${memberId.value}）` : `会员 ${memberId.value}`))
// 会员详情 404：与会员详情页一样显示「没有找到这名会员」（员工按编号定位，404 即档案不存在）。
const memberNotFound = computed(() => memberError.value instanceof ApiError && memberError.value.status === 404)

/** 会员健身资格：`businessDate` 不带按门店时区当天（后端默认），本页不提供日期选择。 */
const {
  data: membership, isPending: membershipPending, isError: membershipFailed,
  error: membershipError, refetch: membershipRefetch,
} = useQuery({
  queryKey: ['gym-membership', owner, memberId, 'today'],
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[2] as EntityId
    const view = await entitlementApi.getGymMembership(id, undefined, signal)
    if (!isGymMembershipView(view)) throw invalidEntitlementResponse()
    return view
  },
  enabled: computed(() => memberId.value !== ''),
})

/** 今日入场记录：404 已在接口适配层转成 null（今日尚未入场是正常分支）。 */
const {
  data: today, isPending: todayPending, isError: todayFailed,
  error: todayError, refetch: todayRefetch,
} = useQuery({
  queryKey: ['entry-today', owner, memberId],
  queryFn: async ({ queryKey, signal }): Promise<EntryView | null> => {
    const id = queryKey[2] as EntityId
    const view = await entryApi.getTodayEntry(id, signal)
    if (view !== null && !isEntryView(view)) throw invalidEntryResponse()
    return view
  },
  enabled: computed(() => memberId.value !== ''),
})

/** 候选卡来源：该会员生效中的卡（同键前缀与卡列表页共用缓存）。 */
const cardsParams = computed<GymCardListParams>(() => ({
  page: 1, pageSize: 100, memberId: memberId.value, status: 'active',
}))
const {
  data: cards, isPending: cardsPending, isError: cardsFailed,
  error: cardsError, refetch: cardsRefetch,
} = useQuery({
  queryKey: ['gym-cards', owner, cardsParams],
  queryFn: async ({ queryKey, signal }): Promise<Page<GymCardView>> => {
    const params = queryKey[2] as GymCardListParams
    const page = await entitlementApi.listGymCards(params, signal)
    if (!isGymCardPage(page)) throw invalidEntitlementResponse()
    return page
  },
  // 今日已有记录时右栏只展示首次记录，不需要候选来源。
  enabled: computed(() => memberId.value !== '' && today.value === null),
})

/** 与资格的 eligibleCardIds 取交集后的单选候选；资格还未知时先给空列表。 */
const options = computed<EntrySourceOption[]>(() => {
  const page = cards.value
  const eligible = membership.value
  if (!page || !eligible) return []
  const allowed = new Set(eligible.eligibleCardIds)
  return page.items
    .filter(card => allowed.has(card.id))
    .map(card => card.kind === 'duration'
      ? {
          key: `duration_gym_card:${card.id}`, kind: 'duration_gym_card' as const, id: card.id,
          name: card.name, detail: `${formatDate(card.validFrom)} ～ ${formatDate(card.validUntil)}`,
        }
      : {
          key: `visit_gym_card:${card.id}`, kind: 'visit_gym_card' as const, id: card.id,
          name: card.name, detail: `剩余 ${card.remainingEntries} / ${card.totalEntries} 次`,
          note: '入场将扣减 1 次',
        })
})

const selectedKey = ref('')
// 候选列表变化（换会员、资格刷新）后，失效的选择清掉。
watch(options, next => {
  if (selectedKey.value !== '' && !next.some(option => option.key === selectedKey.value)) selectedKey.value = ''
})

const cardsLink = computed(() => ({ path: '/entitlements/cards', query: { memberId: memberId.value } }))

/** 把选中的候选还原成提交用的来源对象。 */
function toSource(key: string): EntrySourceInput | null {
  const option = options.value.find(item => item.key === key)
  if (!option) return null
  if (option.kind === 'booking') return { kind: 'booking', bookingId: option.id }
  return { kind: option.kind, gymCardId: option.id }
}

const phase = ref<Phase>('idle')
/** 是否处于待核实面板：上次提交结果未知（或进入页面时恢复了记录），页面只提供按编号核实。 */
const panel = ref(false)
/** 待核实面板里的核实说明：unchecked 还没有核实结果，failed 核实本身失败（notFound 直接恢复表单）。 */
const note = ref<'unchecked' | 'failed'>('unchecked')
/** 定论后的入场记录与标题：提交成功是「登记成功」，核实查到是「找到入场记录」（不声称由本次提交建立）。 */
const result = ref<EntryView | null>(null)
const resultTitle = ref('找到入场记录')
const formNotice = ref<string | null>(null)
/** 待核实的命令记录；发送前写入，定论（成功或未建立）后移除。 */
const record = ref<PendingCommand<EntryInput> | null>(null)

// 换会员后清掉上一位会员的结果与提示；record、panel、note 是账号级的待核实命令，不随会员重置。
watch(memberId, () => {
  result.value = null
  resultTitle.value = '找到入场记录'
  formNotice.value = null
  selectedKey.value = ''
})

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')

/** 待核实面板的说明文字：写明会员与冻结的来源（候选里的名称匹配不到时回落编号）。 */
const pendingMessage = computed(() => {
  const command = record.value
  if (command && isEntryInput(command.input)) {
    const source = command.input.source
    const kindLabel = source.kind === 'booking' ? '当日预约' : source.kind === 'visit_gym_card' ? '次卡' : '期限卡'
    const sourceId = source.kind === 'booking' ? source.bookingId : source.gymCardId
    const name = options.value.find(item => item.kind === source.kind && item.id === sourceId)?.name
    const sourceText = name ? `${kindLabel} ${name}` : `${kindLabel} 编号 ${sourceId}`
    return `入场登记结果未知（会员 ${command.input.memberId}，来源：${sourceText}）。请核实。`
  }
  return '入场登记结果未知。请核实。'
})

/** 页面已卸载：之后请求才成功时不动记录（见 confirmed）。 */
let unmounted = false

// 进入页面时已有本账号的入场待核实记录（刷新、或从横幅进来）：直接进待核实面板并自动核实一次。
const existing = pendingCommands.listFor(owner.value).find(item => item.operation === 'register_entry')
if (existing && isEntryInput(existing.input)) {
  record.value = { ...existing, input: existing.input }
  panel.value = true
  // 地址栏对准记录里的会员（从横幅进入时没有编号、或停在别的会员页面）：右栏立即显示待核实内容。
  // 核实等地址栏对准后再开始：换会员会重置结果与提示，先对准可以保住核实的定论不被清掉。
  const aligning = memberId.value === existing.input.memberId
    ? null
    : router.replace({ query: { ...route.query, memberId: existing.input.memberId } })
  void (aligning ?? Promise.resolve()).then(() => verify())
}

/** 组装并提交一次登记：发送前写入待核实记录，结果未知后只读核实。 */
async function submit(): Promise<void> {
  if (busy.value || record.value || today.value !== null) return
  formNotice.value = null
  const source = toSource(selectedKey.value)
  if (!source || memberId.value === '') return
  const command: PendingCommand<EntryInput> = {
    requestId: newRequestId(), operation: 'register_entry',
    input: { memberId: memberId.value, source }, savedAt: new Date().toISOString(),
  }
  // 先存记录再发请求：存不下来就不发，避免结果未知时没有编号可查。
  try {
    pendingCommands.save(owner.value, command)
  } catch {
    formNotice.value = STORAGE_ERROR
    return
  }
  record.value = command
  phase.value = 'submitting'
  await send(command)
}

/** 发送一次登记：明确拒绝恢复表单，结果未知转核实，成功进定论态。 */
async function send(command: PendingCommand<EntryInput>): Promise<void> {
  try {
    const view = await entryApi.registerEntry(command.input, command.requestId)
    // 2xx 但响应体不是入场记录：结果按未知处理，记录保留、停在待核实面板。
    if (!isEntryView(view)) {
      enterPanel()
      return
    }
    confirmed(view, '登记成功', command)
  } catch (error) {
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
      phase.value = 'idle'
      await verify()
      return
    }
    if (error.status === 401) {
      // 登录失效由全局处理器回登录页，记录留给原账号重新登录后核实。
      enterPanel()
      return
    }
    // 明确被拒绝（403 / 404 / 409）：记录清除，表单恢复可改选，改选后重试用新请求编号。
    forgetRecord()
    panel.value = false
    phase.value = 'idle'
    // 拒绝提示按会员展示：在途换了会员后，上一位会员的后端原句不写进新会员的页面。
    if (command.input.memberId === memberId.value) formNotice.value = error.payload.message
    // 候选与资格的缓存一并失效：卡作废或资格变化导致的拒绝，重试前能看到新的候选。
    void queryClient.invalidateQueries({ queryKey: ['gym-cards', owner.value] })
    void queryClient.invalidateQueries({ queryKey: ['gym-membership', owner.value] })
  }
}

/** 进入待核实面板：复位阶段并停留在这里等用户核实，期间没有「登记入场」按钮。 */
function enterPanel(): void {
  phase.value = 'idle'
  panel.value = true
  note.value = 'unchecked'
}

/** 按请求编号核实登记结果；只读，不重发提交。 */
async function verify(): Promise<void> {
  const command = record.value
  if (!command || phase.value === 'verifying') return
  // 先进面板再核实：自动核实失败时页面也停在待核实面板，而不是落回登记表单。
  panel.value = true
  phase.value = 'verifying'
  note.value = 'unchecked'
  try {
    const view = await entryApi.getEntryByRequest(command.requestId)
    // 2xx 但响应体不是入场记录：这次核实不算数，按核实失败处理，记录保留。
    if (!isEntryView(view)) {
      note.value = 'failed'
      return
    }
    confirmed(view, '找到入场记录', command)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      // 本次登记未建立：移除记录，恢复表单；重新登记是新的提交（新请求编号）。
      forgetRecord()
      panel.value = false
      note.value = 'unchecked'
      // 提示按会员展示：在途换了会员后，不带进新会员的页面。
      if (command.input.memberId === memberId.value) {
        formNotice.value = '该请求编号没有入场记录，本次登记未建立。可以重新选择来源登记。'
      }
      return
    }
    if (error instanceof ApiError && error.status === 409) {
      // 编号被别的操作占用：这份记录已无法核实，清掉后按新提交重新开始。
      forgetRecord()
      panel.value = false
      if (command.input.memberId === memberId.value) formNotice.value = REQUEST_ID_CONFLICT
      return
    }
    // 其余失败（网络、5xx）：记录保留，面板说明暂时无法核实，用户可稍后再查。
    note.value = 'failed'
  } finally {
    phase.value = 'idle'
  }
}

function confirmed(view: EntryView, title: string, command: PendingCommand<EntryInput>): void {
  // 定论即回到就绪：提交与核实阶段都结束，之后页面不再有在途操作。
  phase.value = 'idle'
  // 让今日记录、资格、候选来源与卡详情缓存失效，回到页面时看到已入场状态与扣次后的余额。
  // invalidateQueries 的键不解包响应式引用，这里传当前值。
  void queryClient.invalidateQueries({ queryKey: ['entry-today', owner.value] })
  void queryClient.invalidateQueries({ queryKey: ['gym-membership', owner.value] })
  void queryClient.invalidateQueries({ queryKey: ['gym-cards', owner.value] })
  void queryClient.invalidateQueries({ queryKey: ['gym-card', owner.value] })
  // 提交在途时离开了页面，请求在卸载后才成功：记录留给下次进入（沿建档页的定案）。
  if (unmounted) return
  // 这以上是账号级动作：清记录、关面板、复位核实说明，换了会员也照常执行。
  forgetRecord()
  panel.value = false
  note.value = 'unchecked'
  // 以下按会员展示：页面仍显示这次命令所属会员时才写定论，在途换了会员后
  // 上一位会员的结果卡不写进新会员的页面（与会员修改页同一口径）。
  if (command.input.memberId === memberId.value) {
    result.value = view
    resultTitle.value = title
    selectedKey.value = ''
  }
}

function forgetRecord(): void {
  const current = record.value
  if (current) pendingCommands.remove(owner.value, { operation: current.operation, requestId: current.requestId })
  record.value = null
}

/** 结果卡里来源显示的卡名：在候选里按卡编号匹配（期限卡、次卡）；预约来源或匹配不到时不带名。 */
function sourceNameFor(view: EntryView): string | undefined {
  const authorization = view.authorization
  if (authorization.kind === 'booking') return undefined
  return options.value.find(item => item.kind === authorization.kind && item.id === authorization.gymCardId)?.name
}

onBeforeUnmount(() => { unmounted = true })

// 离开确认：表单已选来源未提交时用对话框询问；待核实与已定论直接离开。
const dirty = computed(() => record.value === null && panel.value === false && selectedKey.value !== '' && today.value === null)
const { confirming, resolveLeave, message: leaveMessage } = useLeaveGuard(dirty, '已选择的入场来源还没有登记，离开后需要重新选择。')

/** MemberPicker 的候选搜索：复用会员列表接口，按姓名关键字取前 10 条。 */
async function searchMembers(keyword: string): Promise<MemberPickerOption[]> {
  const page = await memberApi.listMembers({ page: 1, pageSize: 10, keyword })
  return page.items.filter(item => isMemberView(item))
}

function selectMember(next: string): void {
  // 已选来源跟着旧会员，换人后失效，交给 watch 清掉。
  const rest = { ...route.query, memberId: next }
  void router.replace({ query: rest })
}

function changeMember(): void {
  selectedKey.value = ''
  const rest = { ...route.query }
  delete rest.memberId
  void router.replace({ query: rest })
}
</script>
