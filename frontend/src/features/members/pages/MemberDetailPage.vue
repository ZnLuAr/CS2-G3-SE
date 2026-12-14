<template>
  <div class="page">
    <!-- 「没有找到这名会员」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="isFront && !notFound" class="back" :to="exit.to">{{ exit.label }}</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这名会员" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exit.to">{{ exit.label }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载会员资料…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="会员资料加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <NoticeBar v-if="justSaved" variant="ok"><p>资料已保存</p></NoticeBar>
      <!-- 已有资料后后台刷新（数据过期后窗口重新可见、或回到本页）失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="会员资料刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 归档 / 恢复命令的一次性提示：明确失败显示后端说明，成功提示新状态 -->
      <NoticeBar v-if="commandError" variant="err">{{ commandError }}</NoticeBar>
      <NoticeBar v-if="commandNotice" variant="ok">{{ commandNotice }}</NoticeBar>
      <!-- 结果未知：不重发归档或恢复请求，按后端回填的会员编号核实；member-status-pending 用来限定本提示条按钮的最小宽度 -->
      <NoticeBar v-if="pending.active" variant="warn" title="结果待核实" class="member-status-pending">
        <p v-if="pending.phase === 'verifying'">正在查询操作结果…</p>
        <p v-else>暂时无法确认这次{{ pendingAction }}是否成功，请点“刷新核对”核对结果后再决定是否重新{{ pendingAction }}。</p>
        <template #actions>
          <button type="button" class="btn btn-secondary" :disabled="pending.phase === 'verifying'" @click="verifyOutcome()">
            {{ pending.phase === 'verifying' ? '正在查询…' : '刷新核对' }}
          </button>
          <button type="button" class="btn btn-secondary" :disabled="pending.phase === 'verifying'" @click="resubmit">重新{{ pendingAction }}</button>
        </template>
      </NoticeBar>
      <section class="detail-block" aria-label="基本资料">
        <div class="detail-grid">
          <MemberCard :member="data" />

          <div class="sheet detail">
            <dl class="kv">
              <dt>联系方式</dt>
              <!-- 详情页给有权限的角色看完整号码；列表页才脱敏 -->
              <dd :class="data.phone ? 'num' : 'empty-cell'">{{ data.phone || '—' }}</dd>
              <dt>状态</dt>
              <dd><StatusBadge :status="data.status" /></dd>
              <dt>建档时间</dt>
              <dd class="num">{{ formatDateTime(data.createdAt) || '—' }}</dd>
              <dt>更新时间</dt>
              <dd class="num">{{ formatDateTime(data.updatedAt) || '—' }}</dd>
              <template v-if="data.archivedAt">
                <dt>归档时间</dt>
                <dd class="num">{{ formatDateTime(data.archivedAt) || '—' }}</dd>
              </template>
            </dl>
            <div v-if="isFront" class="member-detail-actions">
              <RouterLink class="btn btn-primary" :to="editPath">修改资料</RouterLink>
              <!-- 归档 / 恢复仅管理员可见（服务端 403 兜底）；归档是破坏性倾向的操作用危险色，恢复用次按钮，保持「修改资料」是本页唯一主按钮 -->
              <button
                v-if="isAdmin"
                type="button"
                class="btn"
                :class="data.status === 'active' ? 'btn-danger' : 'btn-secondary'"
                :disabled="busy || pending.active"
                @click="openConfirm"
              >
                {{ statusAction }}
              </button>
            </div>
          </div>
        </div>
        <p class="footnote">时间按浏览器时区显示。</p>
      </section>

      <section class="related-block" :aria-labelledby="relatedTitle">
        <h2 :id="relatedTitle" class="section-title">关联业务</h2>
        <!-- 资格摘要：一行数据摘要，失败只降级为小字提示，不阻塞页面其余内容 -->
        <section v-if="canSeeEntitlements" class="sheet entitlement-summary" aria-label="健身资格">
          <p v-if="membershipPending">健身资格：查询中…</p>
          <p v-else-if="membershipError" class="footnote">资格加载失败，可稍后重查。</p>
          <p v-else-if="membership">
            健身资格：<template v-if="membership.isMember"><strong>生效中</strong>（可用来源 <span class="num">{{ membership.eligibleCardIds.length }}</span> 张）</template><template v-else>无</template>
          </p>
        </section>
        <ul class="sheet related">
          <li v-for="item in relatedItems" :key="item.label" class="related__row">
            <span>{{ item.label }}</span>
            <RouterLink v-if="item.to" class="related__link" :to="item.to">查看</RouterLink>
            <span v-else class="related__todo">相关功能未实现</span>
          </li>
        </ul>
      </section>

      <!-- 确认对话框只随管理员视角渲染（它常驻 DOM，取消按钮是主按钮样式，放在详情面板外不参与面板里的主按钮计数） -->
      <ConfirmDialog
        v-if="isAdmin"
        v-model:open="confirming"
        :title="confirmTarget.status === 'archived' ? '归档档案？' : '恢复档案？'"
        :message="confirmMessage"
        :confirm-label="confirmTarget.status === 'archived' ? '归档档案' : '恢复档案'"
        :danger="confirmTarget.status === 'archived'"
        @confirm="submitStatus()"
      />
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, onUnmounted, reactive, ref, useId, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import StatusBadge from '../../../shared/components/StatusBadge.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { frontRoles, roleHome } from '../../../shared/navigation'
import { invalidEntitlementResponse, isGymMembershipView, useEntitlementApi } from '../../products/entitlements/api'
import { isMemberView, malformedMemberView, useMemberApi, type MemberStatus, type MemberView } from '../api'
import { cacheWriteMark, writtenSince, type CacheWrite } from '../cacheWrite'
import MemberCard from '../components/MemberCard.vue'
import { memberDetailPath } from '../listQuery'
import { takeMemberSaved } from '../savedNotice'

/** 「关联业务」节里仍是占位的行；权益两行在 relatedItems 里按角色换成链接。 */
const RELATED_TODO_ITEMS: readonly string[] = [
  '预约记录', '订单记录', '入场记录', '课程推荐', '体测记录', '账号关联',
]

const api = useMemberApi()
const route = useRoute()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const role = auth.actor?.role
const isFront = role !== undefined && frontRoles.includes(role)

/** 要查询的会员编号：前台与管理员从路由参数取，会员的 /profile 没有参数，只查账号关联的本人档案。 */
const memberId = computed<EntityId | undefined>(() => {
  const param = route.params.memberId
  if (param !== undefined) return isEntityId(param) ? param : undefined
  const own = auth.actor?.memberId
  return isEntityId(own) ? own : undefined
})

/** 本页详情查询与详情缓存共用的键：查询、缓存写入、取消与失效都经它构造，避免同一个键写散后各改各的。 */
function detailKey(subject: EntityId): readonly unknown[] {
  return ['member', owner, subject]
}

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号，取消信号交给接口适配。
// 2xx 响应体先过 isMemberView 再写缓存：修改资料页共用这个缓存键载入原值，只对自己发出的请求过形状检查，
// 详情页放进缓存的畸形对象会原样流进那里的表单，所以在这里拦下（形状不对按加载失败处理，可重试）。
const { data, isPending, isError, error, refetch } = useQuery({
  // 键包成 computed 跟随路由参数指向的会员；memberId 缺失（编号不合法或账号未关联档案）时查询已禁用，
  // 占位的空字符串不会用于取数，也不会与任何真实编号（不以 0 开头的正整数）相撞。
  queryKey: computed(() => detailKey(memberId.value ?? '')),
  queryFn: async ({ queryKey, signal }) => {
    const view = await api.getMember(queryKey[2] as EntityId, signal)
    if (!isMemberView(view)) throw malformedMemberView()
    return view
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这名会员」。
  enabled: computed(() => memberId.value !== undefined),
})

// 从修改资料页保存成功回来时带的一次性标记：读到一次即清，刷新或再次进入不再显示。
const justSaved = memberId.value !== undefined && takeMemberSaved(memberId.value)

/** 后端对「档案不存在」和「越权查看」统一返回 404（不泄露档案是否存在），编号不合法也归到同一种展示。 */
const notFound = computed(() => memberId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

const notFoundMessage = computed(() => {
  if (memberId.value !== undefined) return '这名会员的档案不存在，或当前账号无法查看。'
  return route.params.memberId !== undefined ? '会员编号应是不以 0 开头的正整数，请从会员列表重新进入。' : '当前账号尚未关联会员档案。'
})

/** 返回入口：详情页不进侧栏，前台和管理员从各自的会员列表进来，返回时回到那张列表；会员回到首页。 */
const exit = role === 'admin' ? { label: '返回会员列表', to: '/admin/members' }
  : role === 'receptionist' ? { label: '返回会员列表', to: '/front/members' }
    : { label: '返回首页', to: roleHome.member }

const editPath = computed(() => (data.value ? `${memberDetailPath(data.value.id)}/edit` : ''))

/** 权益页的路由门槛是 member、receptionist、admin：教练看不到链接，也不查资格摘要。 */
const canSeeEntitlements = role === 'member' || (role !== undefined && frontRoles.includes(role))

/** 权益两行按视角生成链接：员工带 memberId 定位该会员，会员本人不带参数（查的就是本人）。 */
const relatedItems = computed<ReadonlyArray<{ label: string; to?: string }>>(() => {
  const scope = memberId.value !== undefined && role !== 'member' ? `?memberId=${memberId.value}` : ''
  return [
    { label: '健身房卡与入场资格', to: canSeeEntitlements ? `/entitlements/cards${scope}` : undefined },
    { label: '私教课包', to: canSeeEntitlements ? `/entitlements/packages${scope}` : undefined },
    ...RELATED_TODO_ITEMS.map(label => ({ label })),
  ]
})

/** 会员的健身资格摘要：一行数据摘要（生效中带可用来源张数，或无）；失败只降级为小字，不阻塞页面。 */
const entitlementApi = useEntitlementApi()
const { isPending: membershipPending, isError: membershipError, data: membership } = useQuery({
  queryKey: ['gym-membership', owner, memberId, 'today'],
  queryFn: async ({ signal }) => {
    const view = await entitlementApi.getGymMembership(memberId.value as EntityId, undefined, signal)
    if (!isGymMembershipView(view)) throw invalidEntitlementResponse()
    return view
  },
  enabled: computed(() => canSeeEntitlements && memberId.value !== undefined),
})

const relatedTitle = useId()

const queryClient = useQueryClient()
// 归档 / 恢复操作仅管理员可见；前台尝试调用由服务端 403 兜底，会员的 /profile 没有这个入口。
const isAdmin = role === 'admin'

// 归档 / 恢复命令的状态：confirming 是确认对话框开关，busy 只覆盖 POST 在途；
// commandError 与 commandNotice 是命令的一次性提示；pending 是结果待核实态。
const confirming = ref(false)
/** 确认对话框打开那一刻记下的目标：会员编号、姓名（写进正文）与要提交的状态。对话框的标题、正文、确认按钮与提交
 *  都只用这一份，不随之后的详情刷新变化；对话框关闭（确认、取消、路由切换、状态已变）时清空。 */
const confirmTarget = reactive<{ id: EntityId | null; name: string; status: MemberStatus | null }>(
  { id: null, name: '', status: null })
const busy = ref(false)
// 命令在途时它作用的会员编号：页面卸载或原地切到另一名会员时按它让相关缓存过期；命令得出结论后清空。
let busySubject: EntityId | null = null
const commandError = ref<string | null>(null)
const commandNotice = ref<string | null>(null)
// 结果待核实：phase verifying 正在按编号查询；target 本次提交的目标状态；subject 命令作用的会员编号；
// recordId 后端回填的编号，没有时刷新核对退化为按本页会员编号查询。
const pending = reactive<{ active: boolean; phase: 'idle' | 'verifying'; target: MemberStatus; recordId: EntityId | null; subject: EntityId | null }>(
  { active: false, phase: 'idle', target: 'active', recordId: null, subject: null })

// 命令尝试序号：每次发起归档 / 恢复命令、路由参数切到另一名会员时各加一。每个异步流程（命令、核实、
// 写缓存）在起点记下当时的序号，每次等待返回后序号仍是记下的那次，才说明这中间没有发生过卸载、切换
// 或更新的命令。进入待核实态不改变序号（同一次命令），所以命令自己的收尾仍能清掉进行中。
let attemptSeq = 0
// 页面卸载或路由参数切到另一名会员后，迟到的命令结果只做缓存处理，不再写页面状态。
let alive = true

/** 这次异步流程是否仍拥有页面状态：页面仍挂载、序号仍是自己记下的那次、命令作用的会员仍是页面当前会员。 */
function owns(attempt: number, subject: EntityId): boolean {
  return alive && attempt === attemptSeq && subject === memberId.value
}

/** 让命令作用的那名会员的详情缓存与会员列表缓存过期：命令在途或待核实态未解决就被放弃时用，下次进入页面时重查。 */
function expireForAbandoned(subject: EntityId): void {
  void queryClient.invalidateQueries({ queryKey: detailKey(subject) })
  void queryClient.invalidateQueries({ queryKey: ['members', owner] })
}

/** 页面正要放弃的未解决命令（在途或待核实态）作用的会员编号；没有未解决的命令时为 null。 */
function unresolvedSubject(): EntityId | null {
  if (busy.value && busySubject !== null) return busySubject
  if (pending.active && pending.subject !== null) return pending.subject
  return null
}

onUnmounted(() => {
  alive = false
  // 带着未解决的命令离开：详情与列表缓存里可能还是命令前的旧状态，先让它们过期，30 秒内再进来也会重查。
  const subject = unresolvedSubject()
  if (subject !== null) expireForAbandoned(subject)
})

/** 打开确认对话框：记下这一刻的目标（会员编号、姓名与要提交的状态），之后对话框只呈现与提交这一份。 */
function openConfirm(): void {
  const current = data.value
  if (!current) return
  confirmTarget.id = current.id
  confirmTarget.name = current.name
  // 要提交的状态与当时按钮的方向一致：有效会员归档，其余恢复。
  confirmTarget.status = current.status === 'active' ? 'archived' : 'active'
  confirming.value = true
}

const confirmMessage = computed(() => {
  if (confirmTarget.id === null) return ''
  const target = `${confirmTarget.name}（编号 ${confirmTarget.id}）`
  if (confirmTarget.status === 'archived') return `将归档会员 ${target}。归档后保留全部历史与账号关联，该会员不能再购买产品或新建预约。`
  return `将恢复会员 ${target}。恢复后可以重新购买产品与预约。`
})

// 对话框开着时详情刷新带回来的状态已经不是打开时的那一种（例如另一名管理员已经归档或恢复了这名会员），
// 或者页面上已经不是这名会员：记下的目标不再成立，关掉对话框；要操作就重新点按钮，按当时的状态重新确认。
watch([data, confirming], ([view, open]) => {
  if (!open || confirmTarget.status === null) return
  const stillImplied = view !== undefined && view.id === confirmTarget.id
    && (view.status === 'active' ? 'archived' : 'active') === confirmTarget.status
  if (!stillImplied) confirming.value = false
})

// 对话框关掉（确认、取消、路由切换、状态已变）之后记下的目标不再使用，清空。
watch(confirming, (open) => {
  if (!open) { confirmTarget.id = null; confirmTarget.name = ''; confirmTarget.status = null }
})

/** 归档 / 恢复按钮文案：提交中显示进行时；核实期间由待核实提示条驱动反馈，按钮文案保持原样。 */
const statusAction = computed(() => {
  if (!data.value) return ''
  if (busy.value) return data.value.status === 'active' ? '正在归档…' : '正在恢复…'
  return data.value.status === 'active' ? '归档档案' : '恢复档案'
})

/** 待核实提示条按本次命令的动作说话：说明与「重新归档 / 重新恢复」按钮都用它，不出现不说明提交什么的「重新提交」。 */
const pendingAction = computed(() => (pending.target === 'archived' ? '归档' : '恢复'))

/** 提交归档或恢复；explicit 是「重新归档 / 重新恢复」传入的原目标状态，不在核实后的中间态上重算方向。 */
async function submitStatus(explicit?: MemberStatus): Promise<void> {
  const current = data.value
  // 「重新归档 / 重新恢复」：待核实记录先收起（提示条不显示，命令按钮由 busy 控制），新命令有结论之前留在本地，
  // 被明确拒绝（不含 401 与 404：401 由全局处理，404 重新拉详情）时放回。直接点按钮提交时没有上一条记录。
  if (!current || busy.value || (pending.active && explicit === undefined)) return
  // 对话框确认：目标与作用的会员取打开那一刻记下的那一份，不在确认时重读当前状态；
  // 「重新归档 / 重新恢复」：目标取传入的原状态，作用的是本页会员。
  const target = explicit ?? confirmTarget.status
  const subject = explicit === undefined ? confirmTarget.id : current.id
  if (target === null || subject === null) return
  const resumed = pending.active
  const resumedRecordId = pending.recordId
  if (pending.active) {
    pending.active = false
    pending.phase = 'idle'
    pending.recordId = null
    pending.subject = null
  }
  confirming.value = false
  // 发起命令时记下加一后的尝试序号：之后每次等待返回都以它判断这次命令是否仍拥有页面。
  const attempt = ++attemptSeq
  busy.value = true
  busySubject = subject
  commandError.value = null
  commandNotice.value = null
  // 命令发出前记下详情缓存的写入标记：返回后标记没变才把返回的档案直接写进缓存，变了只失效（见 applyResult）。
  const snapshot = cacheWriteMark(queryClient, detailKey(subject))
  try {
    const updated = await api.setMemberStatus(subject, target)
    // 2xx 但响应体不是档案对象：结果按未知处理，没有编号可查。
    if (!isMemberView(updated)) { enterPending(attempt, target, null, subject); return }
    await applyResult(updated, attempt, subject, snapshot)
  } catch (caught) {
    if (!(caught instanceof ApiError)) { enterPending(attempt, target, null, subject); return }
    if (isUnknownOutcome(caught)) {
      // 结果未知：不重发命令，按后端回填的编号自动核实一次；exit 由全局处理跳服务不可用页。
      enterPending(attempt, target, caught.payload.recordId, subject)
      if (owns(attempt, subject) && caught.payload.action !== 'exit') void verifyOutcome(attempt)
      return
    }
    if (caught.status === 404) {
      // 档案已不存在或不可见：重新拉详情，页面按既有 404 逻辑替换为「没有找到这名会员」。
      if (owns(attempt, subject)) {
        commandError.value = null
        void refetch()
      }
      return
    }
    // 401 由全局处理器回登录页；403 / 409 / 422 显示后端说明，数据与按钮状态不变。
    if (caught.status !== 401 && owns(attempt, subject)) {
      commandError.value = loadFailureMessage(caught)
      // 重新提交被明确拒绝（401 与 404 不进这个分支：401 由全局处理，404 在上面重新拉详情）：上一条命令的结果仍然未知，
      // 放回收起的待核实记录（仍可刷新核对、离开时仍让缓存
      // 过期），并让相关缓存过期。
      if (resumed) {
        pending.active = true
        pending.phase = 'idle'
        pending.target = target
        pending.recordId = resumedRecordId
        pending.subject = subject
        expireForAbandoned(subject)
      }
    }
  } finally {
    // 只有仍拥有页面的命令才清进行中：另一名会员的新命令在途时，被替换的旧命令不能提前放开按钮。
    if (owns(attempt, subject)) {
      busy.value = false
      busySubject = null
    }
  }
}

/** 进入结果待核实态；这次命令已不拥有页面时只让相关缓存过期，下次进入页面时重查。 */
function enterPending(attempt: number, target: MemberStatus, recordId: EntityId | null, subject: EntityId): void {
  if (!owns(attempt, subject)) {
    expireForAbandoned(subject)
    return
  }
  pending.active = true
  pending.phase = 'idle'
  pending.target = target
  pending.recordId = recordId
  pending.subject = subject
}

/** 核实命令结果：查到的状态等于目标按成功处理；仍是原状态或查不到都停在待核实态，等用户选「刷新核对」或「重新归档 / 重新恢复」。 */
async function verifyOutcome(attempt: number = attemptSeq): Promise<void> {
  // 没有后端回填的编号时用本页会员编号（操作目标就是它）；目标状态在起点一并记下，等待期间它可能已被新命令改掉。
  const id = pending.recordId ?? memberId.value
  const subject = pending.subject ?? id
  const target = pending.target
  if (!id || !subject || pending.phase === 'verifying') return
  pending.phase = 'verifying'
  // 核实读取发出前记下详情缓存的写入标记：读回后标记没变才把查到的档案直接写进缓存，变了只失效（见 applyResult）。
  const snapshot = cacheWriteMark(queryClient, detailKey(subject))
  try {
    // 核实直接读接口、不经过查询缓存：查询库对同一个键已有在途请求时会直接复用它，同一会员新一次命令的核实
    // 就会等到新命令之前发出的旧读取；直接读取同样不会把页面详情查询翻成错误态，404 与读取失败只意味着
    // 「暂时无法确认」。
    const view = await api.getMember(id)
    // 被替换的那次核实（页面已卸载、切到另一名会员或新命令已接管）不改这次等待期间的页面状态；
    // 查到目标状态的迟到核实由 applyResult 按迟到口径只失效缓存，仍是原状态的迟到核实什么都不用做。
    if (!isMemberView(view)) {
      if (owns(attempt, subject)) pending.phase = 'idle'
      return
    }
    if (view.status === target) {
      await applyResult(view, attempt, subject, snapshot)
      return
    }
    if (owns(attempt, subject)) pending.phase = 'idle'
  } catch {
    if (owns(attempt, subject)) pending.phase = 'idle'
  }
}

/** 命令成功或核实查到目标状态：写或失效详情缓存、失效会员列表缓存；页面还在原地时显示一次性提示。
 *  snapshot 是命令或核实读取发出前记下的详情缓存写入标记（见 submitStatus 与 verifyOutcome）。 */
async function applyResult(view: MemberView, attempt: number, subject: EntityId, snapshot: CacheWrite): Promise<void> {
  // 这次结果已不拥有页面（卸载、切到另一名会员或有更新的命令）：不写页面状态，也不把返回的档案写进
  // 详情缓存（它可能盖掉这期间别的写入，例如保存的修改资料），只让命令作用的那名会员的缓存过期。
  if (!owns(attempt, subject)) {
    expireForAbandoned(subject)
    return
  }
  // 页面仍在原地：先取消该会员在途的详情查询——归档提交前发出的后台刷新可能在写缓存之后才返回旧状态，
  // 把「已归档」盖回「有效」。已经完成的写入取消拦不住，交给下面的写入标记分辨；取消是异步的，
  // 等待之后重新判断归属，再动缓存。
  await queryClient.cancelQueries({ queryKey: detailKey(subject) })
  if (!owns(attempt, subject)) {
    expireForAbandoned(subject)
    return
  }
  // 详情缓存：请求在途期间没有被别的查询写过（写入标记没变）才直接写入返回的档案（键与详情页 useQuery
  // 相同），状态徽标与归档时间随新数据更新；被写过（例如窗口重新聚焦触发的后台刷新已经显示别人改过的
  // 联系方式）时，手里的这份档案可能比那份旧，不覆盖，只让详情缓存失效（页面挂着详情查询，会立刻重取）。
  const key = detailKey(subject)
  if (writtenSince(cacheWriteMark(queryClient, key), snapshot)) {
    void queryClient.invalidateQueries({ queryKey: key })
  } else {
    queryClient.setQueryData(key, view)
  }
  // 列表缓存按账号整体失效：管理员回到 /admin/members 看到新状态。失效也是异步的，等待之后重新判断
  // 归属才写页面状态。
  await queryClient.invalidateQueries({ queryKey: ['members', owner] })
  if (!owns(attempt, subject)) return
  // 上一轮「重新归档 / 重新恢复」被明确拒绝时留下的错误提示随成功结论一起清掉；核实仍停在待核实态的
  // 那些分支（verifyOutcome 里 phase 置回 idle 的三处）不清，错误提示继续说明上次被拒的原因。
  commandError.value = null
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  pending.subject = null
  commandNotice.value = view.status === 'archived' ? `已归档 ${view.name}。` : `已恢复 ${view.name}。`
}

/** 「重新归档 / 重新恢复」固定重发原目标状态（后端幂等，重复提交同一目标安全），不在待核实的中间态上重算方向；
 *  待核实记录由 submitStatus 收起，被明确拒绝（不含 401 与 404）时放回。 */
function resubmit(): void {
  void submitStatus(pending.target)
}

// 路由参数原地切换（同一组件实例换目标会员）时：上一名会员还有命令在途或待核实态未解决的话，先让它的
// 缓存过期，再把命令尝试序号加一（旧命令与它的核实从此不拥有页面），最后清掉命令状态。
watch(memberId, () => {
  const subject = unresolvedSubject()
  if (subject !== null) expireForAbandoned(subject)
  attemptSeq += 1
  confirming.value = false
  busy.value = false
  busySubject = null
  commandError.value = null
  commandNotice.value = null
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  pending.subject = null
})
</script>
