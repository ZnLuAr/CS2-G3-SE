<template>
  <section ref="root" class="sheet account-panel" aria-label="账号详情">
    <!-- 面板打开后的焦点落点：列表页把面板滚入视口后聚焦这里，读屏立即播报面板内容；视觉上隐藏 -->
    <h3 class="sr-only" tabindex="-1" ref="heading">账号详情</h3>
    <!-- 后端对「账号不存在」统一返回 404：详情替换为说明卡，返回列表并刷新 -->
    <ErrorState v-if="notFound" title="没有找到这个账号" message="这个账号可能已被删除，请刷新账号列表。">
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="emit('refresh-list'); emit('close')">返回列表</button>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载账号详情…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="账号详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="账号详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="commandError" variant="err">{{ commandError }}</NoticeBar>
      <NoticeBar v-if="commandNotice" variant="ok">{{ commandNotice }}</NoticeBar>
      <!-- 结果未知：不重发停用或恢复请求，只按后端给的账号编号核实 -->
      <NoticeBar v-if="pending.active" variant="warn" title="结果待核实">
        <p v-if="pending.phase === 'verifying'">正在查询操作结果…</p>
        <p v-else-if="pending.note === 'notFound'">暂时查不到这次操作的结果，可以稍后再查。</p>
        <p v-else-if="pending.note === 'failed'">暂时无法查询，请稍后再试。</p>
        <p v-else-if="pending.note === 'mismatch'">
          {{ pending.target ? '刚刚查询过，账号仍是停用状态。要恢复就点「重新提交」。' : '刚刚查询过，账号仍是启用状态。要停用就点「重新提交」。' }}
        </p>
        <p v-else>这次提交没有拿到账号编号，请稍后刷新账号列表核对结果。</p>
        <template #actions>
          <button v-if="pending.note !== 'noRecord'" type="button" class="btn btn-secondary" :disabled="pending.phase === 'verifying'" @click="verifyPending">
            {{ pending.phase === 'verifying' ? '正在查询…' : '再查一次' }}
          </button>
          <button v-if="pending.note === 'noRecord'" type="button" class="btn btn-secondary" @click="refreshList">刷新列表</button>
        </template>
      </NoticeBar>

      <dl class="kv">
        <dt>账号编号</dt>
        <dd class="num">{{ data.id }}</dd>
        <dt>用户名</dt>
        <dd>{{ data.username }}</dd>
        <dt>角色</dt>
        <dd>{{ roleLabel(data.role) }}</dd>
        <dt>状态</dt>
        <dd><AccountStatusBadge :active="data.isActive" /></dd>
        <dt>关联会员档案</dt>
        <dd v-if="data.memberId !== null">
          <span class="num">{{ data.memberId }}</span>
          <template v-if="memberName"> · {{ memberName }}</template>
        </dd>
        <dd v-else class="empty-cell">—</dd>
        <dt>关联教练档案</dt>
        <dd v-if="data.coachId !== null" class="num">{{ data.coachId }}</dd>
        <dd v-else class="empty-cell">—</dd>
      </dl>

      <AccountLinkPanel v-if="linkOpen" :account="data" @close="linkOpen = false" />

      <div class="account-panel__actions">
        <!-- 核实到的状态与这次操作的目标不一致时提供重新提交：停用与恢复是幂等的，同一个目标再发一次是安全的，程序不自动重发。 -->
        <button v-if="pending.active && pending.note === 'mismatch'" type="button" class="btn btn-secondary" :disabled="busy" @click="setActive(pending.target)">重新提交</button>
        <button
          type="button"
          class="btn"
          :class="data.isActive ? 'btn-danger' : 'btn-primary'"
          :disabled="busy"
          @click="confirming = true"
        >
          {{ data.isActive ? '停用账号' : '恢复账号' }}
        </button>
        <!-- 会员与教练账号关联档案后才有业务身份；前台与管理员账号不关联档案，没有这个入口。aria-expanded 告诉读屏下方面板是否展开。 -->
        <button v-if="data.role === 'member' || data.role === 'coach'" type="button" class="btn btn-secondary" :disabled="busy" :aria-expanded="linkOpen ? 'true' : 'false'" @click="linkOpen = !linkOpen">
          {{ hasLink(data) ? '移交档案' : '关联档案' }}
        </button>
        <button type="button" class="btn btn-quiet" :disabled="busy" @click="emit('close')">收起</button>
      </div>

      <ConfirmDialog
        v-model:open="confirming"
        :title="data.isActive ? '停用账号？' : '恢复账号？'"
        :message="confirmMessage"
        :confirm-label="data.isActive ? '停用账号' : '恢复账号'"
        :danger="data.isActive"
        @confirm="toggleActive"
      />
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import type { EntityId } from '../../../shared/api/types'
import { useMemberApi } from '../../members/api'
import { isAccountView, useAccountApi, type AccountView } from '../api'
import { roleLabel } from '../validation'
import AccountLinkPanel from './AccountLinkPanel.vue'
import AccountStatusBadge from './AccountStatusBadge.vue'

const props = defineProps<{ accountId: string; openLink?: boolean }>()
const emit = defineEmits<{ close: []; 'refresh-list': [] }>()

const root = ref<HTMLElement | null>(null)
const heading = ref<HTMLElement | null>(null)

/** 列表页在面板打开或切换目标账号后调用：面板滚入视口（scroll-margin-top 预留吸顶顶栏的高度），焦点移到面板标题。 */
function focusPanel(): void {
  root.value?.scrollIntoView({ block: 'start' })
  // preventScroll：滚动对齐已由 scrollIntoView 完成，聚焦本身不再触发浏览器的最小可见滚动。
  heading.value?.focus({ preventScroll: true })
}
defineExpose({ focusPanel })

const api = useAccountApi()
const memberApi = useMemberApi()
const queryClient = useQueryClient()
const router = useRouter()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const isSelfAccount = auth.actor?.accountId === props.accountId

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号与目标编号（行间切换时 prop 变化会换键重查），取消信号交给接口适配。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: computed(() => ['account', owner, props.accountId]),
  queryFn: ({ queryKey, signal }) => api.getAccount(queryKey[2] as string, signal),
})

/** 后端对「账号不存在」和「越权查看」统一返回 404。 */
const notFound = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 404)

/** 会员姓名是附属查询：失败不打断面板，只显示编号。 */
const memberId = computed(() => data.value?.memberId ?? null)
const { data: memberData } = useQuery({
  queryKey: ['member-name', owner, memberId],
  queryFn: ({ queryKey, signal }) => memberApi.getMember(queryKey[2] as EntityId, signal),
  enabled: computed(() => memberId.value !== null),
  retry: false,
})
const memberName = computed(() => memberData.value?.name ?? null)

function hasLink(account: AccountView): boolean {
  return account.memberId !== null || account.coachId !== null
}

/** 从创建面板的「去关联档案」进来时直接展开关联面板。 */
const linkOpen = ref(props.openLink === true)

const confirming = ref(false)
const busy = ref(false)
const commandError = ref<string | null>(null)
const commandNotice = ref<string | null>(null)
/** 结果未知状态：phase verifying 正在按编号查询；note notFound 查到「账号不存在」，failed 查询失败，noRecord 没有编号可查，mismatch 查到的状态与这次操作的目标不一致；target 是这次操作要达到的启用状态。 */
const pending = reactive<{ active: boolean; phase: 'idle' | 'verifying'; note: 'unchecked' | 'notFound' | 'failed' | 'noRecord' | 'mismatch'; recordId: EntityId | null; target: boolean }>({
  active: false, phase: 'idle', note: 'unchecked', recordId: null, target: true,
})

const confirmMessage = computed(() => {
  if (!data.value) return ''
  const target = `${data.value.username}（账号 ${data.value.id}）`
  if (!data.value.isActive) return `将恢复账号 ${target}，恢复后可以重新登录。`
  let message = `将停用账号 ${target}。停用后这个账号无法登录，也无法执行任何业务操作；恢复账号后重新可用。`
  // 停用当前登录的账号会立即返回登录页，提前在对话框里说明，登录页没有机制再补提示。
  if (isSelfAccount) message += '这是你当前登录的账号，停用后将立即返回登录页。'
  return message
})

async function toggleActive(): Promise<void> {
  if (!data.value || busy.value) return
  confirming.value = false
  await setActive(!data.value.isActive)
}

/** 发送停用或恢复请求并处理结果；确认对话框的首次提交与待核实后的「重新提交」都走这里。 */
async function setActive(target: boolean): Promise<void> {
  busy.value = true
  commandError.value = null
  commandNotice.value = null
  pending.active = false
  pending.target = target
  try {
    const updated = await api.setAccountActive(props.accountId, target)
    // 2xx 但响应体不是账号对象：结果按未知处理，没有编号可查。
    if (!isAccountView(updated)) {
      enterPending(null, target)
      return
    }
    await applyActiveResult(updated)
  } catch (caught) {
    if (!(caught instanceof ApiError)) {
      enterPending(null, target)
      return
    }
    if (isUnknownOutcome(caught)) {
      // 结果未知：不自动重发停用或恢复请求，按后端回填的账号编号核实。exit 由全局处理跳服务不可用页。
      enterPending(caught.payload.recordId, target)
      if (caught.payload.action !== 'exit') await verifyPending()
      return
    }
    if (caught.status === 404) {
      // 账号已经不存在：重新拉详情，让面板替换为「没有找到这个账号」。
      commandError.value = null
      void refetch()
      return
    }
    if (caught.status === 409) {
      // 系统至少保留一名启用的管理员：提示后状态不变。
      commandError.value = '系统必须保留至少一名启用的管理员，无法停用。'
      return
    }
    // 401 由全局处理器回登录页；403 与其他失败显示后端说明。
    if (caught.status !== 401) commandError.value = loadFailureMessage(caught)
  } finally {
    busy.value = false
  }
}

function enterPending(recordId: EntityId | null, target: boolean): void {
  pending.active = true
  pending.target = target
  pending.recordId = recordId
  pending.note = recordId === null ? 'noRecord' : 'unchecked'
  pending.phase = 'idle'
}

/** 按账号编号核实停用或恢复的结果；结果未知后的自动核实与用户点「再查一次」都走这里。 */
async function verifyPending(): Promise<void> {
  const id = pending.recordId
  if (!id || pending.phase === 'verifying') return
  pending.phase = 'verifying'
  try {
    const view = await queryClient.fetchQuery({
      queryKey: ['account-verify', owner, id],
      queryFn: ({ signal }) => api.getAccount(id, signal),
      staleTime: 0,
      retry: false,
    })
    if (!isAccountView(view)) {
      pending.phase = 'idle'
      pending.note = 'failed'
      return
    }
    // 查到的状态要与这次操作的目标一致才算成功：不一致说明停用或恢复没有落地，停在待核实并提供「重新提交」。
    if (view.isActive !== pending.target) {
      pending.phase = 'idle'
      pending.note = 'mismatch'
      return
    }
    await applyActiveResult(view)
  } catch (caught) {
    pending.phase = 'idle'
    pending.note = caught instanceof ApiError && caught.status === 404 ? 'notFound' : 'failed'
  }
}

async function applyActiveResult(updated: AccountView): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
  await queryClient.invalidateQueries({ queryKey: ['account', owner, props.accountId] })
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  // 停用的是当前登录账号：本浏览器会话不再以该身份发请求，直接回登录页，不显示本页成功提示（跳转后看不见）。
  if (isSelfAccount && !updated.isActive) {
    auth.clearSession()
    void router.replace({ name: 'login' })
    return
  }
  commandNotice.value = updated.isActive ? `已恢复账号 ${updated.username}。` : `已停用账号 ${updated.username}。`
}

function refreshList(): void {
  void queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
}

// 目标账号切换（面板保持打开，列表里点了另一行）时清掉上一个账号的命令状态与面板展开项。
watch(() => props.accountId, () => {
  linkOpen.value = props.openLink === true
  confirming.value = false
  busy.value = false
  commandError.value = null
  commandNotice.value = null
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
})
</script>
