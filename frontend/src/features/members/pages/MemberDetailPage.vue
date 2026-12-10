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
          <button type="button" class="btn btn-secondary" :disabled="pending.phase === 'verifying'" @click="verifyOutcome">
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
                @click="confirming = true"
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
        <ul class="sheet related">
          <li v-for="item in RELATED_ITEMS" :key="item" class="related__row">
            <span>{{ item }}</span>
            <span class="related__todo">相关功能未实现</span>
          </li>
        </ul>
      </section>

      <!-- 确认对话框只随管理员视角渲染（它常驻 DOM，取消按钮是主按钮样式，放在详情面板外不参与面板里的主按钮计数） -->
      <ConfirmDialog
        v-if="isAdmin"
        v-model:open="confirming"
        :title="data.status === 'active' ? '归档档案？' : '恢复档案？'"
        :message="confirmMessage"
        :confirm-label="data.status === 'active' ? '归档档案' : '恢复档案'"
        :danger="data.status === 'active'"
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
import { isMemberView, malformedMemberView, useMemberApi, type MemberStatus, type MemberView } from '../api'
import MemberCard from '../components/MemberCard.vue'
import { memberDetailPath } from '../listQuery'
import { takeMemberSaved } from '../savedNotice'

/** 「关联业务」节的八行；这些目标页面都还没有实现，所以只列名称，不做成链接。 */
const RELATED_ITEMS: readonly string[] = [
  '健身房卡与入场资格', '私教课包', '预约记录', '订单记录', '入场记录', '课程推荐', '体测记录', '账号关联',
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

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号，取消信号交给接口适配。
// 2xx 响应体先过 isMemberView 再写缓存：修改资料页共用这个缓存键载入原值，只对自己发出的请求过形状检查，
// 详情页放进缓存的畸形对象会原样流进那里的表单，所以在这里拦下（形状不对按加载失败处理，可重试）。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['member', owner, memberId],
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

const relatedTitle = useId()

const queryClient = useQueryClient()
// 归档 / 恢复操作仅管理员可见；前台尝试调用由服务端 403 兜底，会员的 /profile 没有这个入口。
const isAdmin = role === 'admin'

// 归档 / 恢复命令的状态：confirming 是确认对话框开关，busy 只覆盖 POST 在途；
// commandError 与 commandNotice 是命令的一次性提示；pending 是结果待核实态。
const confirming = ref(false)
const busy = ref(false)
const commandError = ref<string | null>(null)
const commandNotice = ref<string | null>(null)
// 结果待核实：phase verifying 正在按编号查询；target 本次提交的目标状态；subject 命令作用的会员编号；
// recordId 后端回填的编号，没有时刷新核对退化为按本页会员编号查询。
const pending = reactive<{ active: boolean; phase: 'idle' | 'verifying'; target: MemberStatus; recordId: EntityId | null; subject: EntityId | null }>(
  { active: false, phase: 'idle', target: 'active', recordId: null, subject: null })
// 页面卸载或路由参数切到另一名会员后，迟到的命令结果只写缓存，不再写页面状态。
let alive = true
onUnmounted(() => { alive = false })

const confirmMessage = computed(() => {
  if (!data.value) return ''
  const target = `${data.value.name}（编号 ${data.value.id}）`
  if (data.value.status === 'active') return `将归档会员 ${target}。归档后保留全部历史与账号关联，该会员不能再购买产品或新建预约。`
  return `将恢复会员 ${target}。恢复后可以重新购买产品与预约。`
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
  if (!current || busy.value || pending.active) return
  const target = explicit ?? (current.status === 'active' ? 'archived' : 'active')
  const subject = current.id
  confirming.value = false
  busy.value = true
  commandError.value = null
  commandNotice.value = null
  try {
    const updated = await api.setMemberStatus(current.id, target)
    // 2xx 但响应体不是档案对象：结果按未知处理，没有编号可查。
    if (!isMemberView(updated)) { enterPending(target, null, subject); return }
    await applyResult(updated, subject)
  } catch (caught) {
    if (!(caught instanceof ApiError)) { enterPending(target, null, subject); return }
    if (isUnknownOutcome(caught)) {
      // 结果未知：不重发命令，按后端回填的编号自动核实一次；exit 由全局处理跳服务不可用页。
      enterPending(target, caught.payload.recordId, subject)
      if (alive && subject === memberId.value && caught.payload.action !== 'exit') void verifyOutcome()
      return
    }
    if (caught.status === 404) {
      // 档案已不存在或不可见：重新拉详情，页面按既有 404 逻辑替换为「没有找到这名会员」。
      commandError.value = null
      if (alive && subject === memberId.value) void refetch()
      return
    }
    // 401 由全局处理器回登录页；403 / 409 / 422 显示后端说明，数据与按钮状态不变。
    if (caught.status !== 401 && alive && subject === memberId.value) commandError.value = loadFailureMessage(caught)
  } finally {
    busy.value = false
  }
}

/** 进入结果待核实态；页面已卸载或已切到另一名会员时只把相关缓存置为过期，下次进入页面时重查。 */
function enterPending(target: MemberStatus, recordId: EntityId | null, subject: EntityId): void {
  if (!alive || subject !== memberId.value) {
    void queryClient.invalidateQueries({ queryKey: ['member', owner, subject] })
    void queryClient.invalidateQueries({ queryKey: ['members', owner] })
    return
  }
  pending.active = true
  pending.phase = 'idle'
  pending.target = target
  pending.recordId = recordId
  pending.subject = subject
}

/** 核实命令结果：查到的状态等于目标按成功处理；仍是原状态或查不到都停在待核实态，等用户选「刷新核对」或「重新归档 / 重新恢复」。 */
async function verifyOutcome(): Promise<void> {
  // 没有后端回填的编号时用本页会员编号（操作目标就是它）。
  const id = pending.recordId ?? memberId.value
  const subject = pending.subject ?? id
  if (!id || !subject || pending.phase === 'verifying') return
  pending.phase = 'verifying'
  try {
    // 核实用独立查询键：404 与查询失败只意味着「暂时无法确认」，不把页面详情翻成错误态。
    const view = await queryClient.fetchQuery({
      queryKey: ['member-verify', owner, id],
      queryFn: ({ signal }) => api.getMember(id, signal),
      staleTime: 0,
      retry: false,
    })
    if (!isMemberView(view)) {
      pending.phase = 'idle'
      return
    }
    if (view.status === pending.target) {
      await applyResult(view, subject)
      return
    }
    pending.phase = 'idle'
  } catch {
    pending.phase = 'idle'
  }
}

/** 命令成功：写入详情缓存、失效会员列表缓存；页面还在原地时显示一次性提示。 */
async function applyResult(view: MemberView, subject: EntityId): Promise<void> {
  // 详情缓存直接写入（键与详情页 useQuery 相同），状态徽标与归档时间随新数据更新。
  queryClient.setQueryData(['member', owner, view.id], view)
  // 列表缓存按账号整体失效：管理员回到 /admin/members 看到新状态。
  await queryClient.invalidateQueries({ queryKey: ['members', owner] })
  // 迟到的成功（页面已卸载或已切到另一名会员）只动缓存，不写页面状态。
  if (!alive || subject !== memberId.value) return
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  pending.subject = null
  commandNotice.value = view.status === 'archived' ? `已归档 ${view.name}。` : `已恢复 ${view.name}。`
}

/** 「重新归档 / 重新恢复」固定重发原目标状态（后端幂等，重复提交同一目标安全），不在待核实的中间态上重算方向。 */
function resubmit(): void {
  const target = pending.target
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  pending.subject = null
  void submitStatus(target)
}

// 路由参数原地切换（同一组件实例换目标会员）时清掉上一名会员的命令状态，旧命令的结果按迟到口径处理。
watch(memberId, () => {
  confirming.value = false
  busy.value = false
  commandError.value = null
  commandNotice.value = null
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  pending.subject = null
})
</script>
