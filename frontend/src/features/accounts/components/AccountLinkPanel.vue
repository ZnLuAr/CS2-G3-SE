<template>
  <div class="account-link" aria-label="关联档案">
    <h3 class="account-link__title">{{ hasLink ? '移交档案' : '关联档案' }}</h3>
    <NoticeBar v-if="panelError" variant="err">{{ panelError }}</NoticeBar>
    <NoticeBar v-if="panelNotice" variant="ok">{{ panelNotice }}</NoticeBar>
    <!-- 结果未知：不重发关联或移交请求，只按后端给的账号编号核实 -->
    <NoticeBar v-if="pending.active" variant="warn" title="结果待核实">
      <p v-if="pending.phase === 'verifying'">正在查询操作结果…</p>
      <p v-else-if="pending.note === 'notFound'">暂时查不到这次操作的结果，可以稍后再查。</p>
      <p v-else-if="pending.note === 'failed'">暂时无法查询，请稍后再试。</p>
      <p v-else>这次提交没有拿到账号编号，请稍后刷新账号列表核对结果。</p>
      <template #actions>
        <button v-if="pending.note !== 'noRecord'" type="button" class="btn btn-secondary" :disabled="pending.phase === 'verifying'" @click="verifyPending">
          {{ pending.phase === 'verifying' ? '正在查询…' : '再查一次' }}
        </button>
        <button v-if="pending.note === 'noRecord'" type="button" class="btn btn-secondary" @click="refreshAll">刷新列表</button>
      </template>
    </NoticeBar>

    <!-- 验收要点：先展示目标账号、旧关联与要关联的档案，确认后才提交 -->
    <dl class="kv account-link__section">
      <dt>目标账号</dt>
      <dd>{{ account.username }}（账号 <span class="num">{{ account.id }}</span>，{{ roleLabel(account.role) }}）</dd>
      <dt>当前关联</dt>
      <dd v-if="currentLinkText">{{ currentLinkText }}</dd>
      <dd v-else class="empty-cell">尚未关联档案</dd>
    </dl>

    <!-- 会员账号搜会员档案；教练档案没有查询接口，只能按编号输入。前台与管理员账号根本不会进这个面板。 -->
    <div v-if="account.role === 'member'" class="account-link__picker">
      <div class="search">
        <input v-model="memberKeyword" class="input" type="search" placeholder="按姓名搜索" aria-label="会员姓名" :readonly="busy" />
        <button type="button" class="btn btn-secondary" :disabled="busy" @click="searchMembers">搜索</button>
      </div>
      <p v-if="memberSearchError" class="field__error" role="alert">{{ memberSearchError }}</p>
      <ul v-if="memberResults.length > 0" class="account-link__results">
        <li v-for="member in memberResults" :key="member.id">
          <span class="num">{{ member.id }}</span>
          <span class="account-link__result-name">{{ member.name }} · <span class="account-link__result-status">{{ member.status === 'archived' ? '已归档' : '有效' }}</span></span>
          <button type="button" class="btn btn-quiet" :disabled="busy" @click="selectMember(member.id)">选择</button>
        </li>
      </ul>
      <!-- 编号直输用与新建表单相同的「标签 → 帮助 → 输入」排法，不靠占位符当标签 -->
      <FormField id="account-link-member-id" label="会员编号" hint="搜索列表里没有时，直接输入会员编号。">
        <template #default="{ id, describedby }">
          <div class="account-link__manual">
            <input
              :id="id"
              v-model="manualMemberId"
              class="input"
              type="text"
              inputmode="numeric"
              maxlength="19"
              :aria-describedby="describedby"
              :readonly="busy"
              @input="onMemberIdInput"
            />
            <button type="button" class="btn btn-secondary" :disabled="busy || !isEntityId(manualMemberId)" @click="selectMember(manualMemberId)">
              使用编号 <span class="num">{{ manualMemberId || '—' }}</span>
            </button>
          </div>
        </template>
      </FormField>
    </div>
    <div v-else-if="account.role === 'coach'" class="account-link__picker">
      <FormField
        id="account-link-coach-id"
        label="教练编号"
        hint="教练档案查询功能尚未提供，请按编号输入。"
        :error="coachIdInvalid ? '教练编号应是不以 0 开头的正整数。' : undefined"
      >
        <template #default="{ id, invalid, describedby }">
          <input
            :id="id"
            v-model="coachIdInput"
            class="input"
            type="text"
            inputmode="numeric"
            maxlength="19"
            :aria-invalid="invalid"
            :aria-describedby="describedby"
            :readonly="busy"
            @input="onCoachIdInput"
          />
        </template>
      </FormField>
    </div>

    <div class="form__actions">
      <button type="button" class="btn btn-quiet" :disabled="busy" @click="emit('close')">取消</button>
      <button
        type="button"
        class="btn btn-secondary"
        :disabled="busy || selected === null || (account.role === 'coach' && coachIdInvalid)"
        @click="confirming = true"
      >
        {{ submitting ? '正在提交…' : hasLink ? '确认移交' : '确认关联' }}
      </button>
    </div>

    <ConfirmDialog
      v-model:open="confirming"
      :title="hasLink ? '确认移交档案？' : '确认关联档案？'"
      :message="confirmMessage"
      :confirm-label="hasLink ? '确认移交' : '确认关联'"
      @confirm="submitLink"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { useMemberApi, type MemberView } from '../../members/api'
import { isAccountView, useAccountApi, type AccountView } from '../api'
import { roleLabel } from '../validation'

const props = defineProps<{ account: AccountView }>()
const emit = defineEmits<{ close: [] }>()

const api = useAccountApi()
const memberApi = useMemberApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

const hasLink = computed(() => props.account.memberId !== null || props.account.coachId !== null)

/** 当前旧关联的描述；会员姓名用附属查询，失败只显示编号。 */
const currentMemberId = computed(() => props.account.memberId)
const { data: currentMember } = useQuery({
  queryKey: ['member-name', owner, currentMemberId],
  queryFn: ({ queryKey, signal }) => memberApi.getMember(queryKey[2] as EntityId, signal),
  enabled: computed(() => currentMemberId.value !== null),
  retry: false,
})
const currentLinkText = computed(() => {
  if (props.account.memberId !== null) {
    const name = currentMember.value?.name
    return `会员 ${props.account.memberId}${name ? ` · ${name}` : ''}`
  }
  if (props.account.coachId !== null) return `教练 ${props.account.coachId}`
  return ''
})

// 会员搜索：关键字提交后才发请求；搜索结果与搜索失败都不影响已选档案。
const memberKeyword = ref('')
const memberResults = ref<MemberView[]>([])
const memberSearchError = ref<string | null>(null)
const manualMemberId = ref('')
const coachIdInput = ref('')
const coachIdInvalid = computed(() => coachIdInput.value !== '' && !isEntityId(coachIdInput.value))
/** 已选档案；null 表示还没选。 */
const selected = ref<EntityId | null>(null)

const confirming = ref(false)
const busy = ref(false)
const submitting = computed(() => busy.value)
const panelError = ref<string | null>(null)
const panelNotice = ref<string | null>(null)
/** 结果未知状态，结构与详情面板的 pending 一致。 */
const pending = reactive<{ active: boolean; phase: 'idle' | 'verifying'; note: 'unchecked' | 'notFound' | 'failed' | 'noRecord'; recordId: EntityId | null }>({
  active: false, phase: 'idle', note: 'unchecked', recordId: null,
})

const confirmMessage = computed(() => {
  const target = selected.value === null ? '' : describeTarget(selected.value)
  const account = `${props.account.username}（账号 ${props.account.id}）`
  if (!hasLink.value) return `将把账号 ${account}关联到 ${target}。`
  let message = `将把账号 ${account}移交到 ${target}。`
  if (currentLinkText.value) message += `原关联的档案 ${currentLinkText.value} 将同时解除关联。`
  return message
})

/** 关联目标与成功提示的描述；搜索结果里的姓名只用于展示与确认文案。 */
function describeTarget(id: EntityId): string {
  if (props.account.role === 'member') {
    const member = memberResults.value.find(item => item.id === id) ?? currentMember.value
    return `会员 ${id}${member && member.id === id ? ` · ${member.name}` : ''}`
  }
  return `教练 ${id}`
}

/** 搜索结果里的姓名只用于展示与确认文案；已归档档案仍可关联（合同允许 active 和 archived 档案登录），不额外拦截。 */
async function searchMembers(): Promise<void> {
  memberSearchError.value = null
  try {
    const page = await memberApi.listMembers({ page: 1, pageSize: 10, keyword: memberKeyword.value.trim() || undefined })
    memberResults.value = page.items
  } catch (error) {
    memberSearchError.value = error instanceof ApiError ? loadFailureMessage(error) : '暂时无法搜索会员，请稍后重试。'
  }
}

/** 只保留数字；值没变化时也把输入框里的非法字符去掉。 */
function onMemberIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  manualMemberId.value = next
}

function onCoachIdInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  coachIdInput.value = next
  selected.value = isEntityId(next) ? next : null
}

function selectMember(id: EntityId): void {
  selected.value = id
}

function clearMessages(): void {
  panelError.value = null
  panelNotice.value = null
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
}

async function submitLink(): Promise<void> {
  if (!props.account || selected.value === null || busy.value) return
  confirming.value = false
  busy.value = true
  clearMessages()
  const target = props.account.role === 'member' ? { memberId: selected.value } : { coachId: selected.value }
  try {
    // 无关联用 POST（首次关联），已有关联用 PUT（移交）；Service 的前置条件与两个动词一一对应。
    const updated = hasLink.value
      ? await api.relinkAccountProfile(props.account.id, target)
      : await api.linkAccountProfile(props.account.id, target)
    // 2xx 但响应体不是账号对象：结果按未知处理。
    if (!isAccountView(updated)) {
      enterPending(null)
      return
    }
    await applyLinkResult(updated)
  } catch (caught) {
    if (!(caught instanceof ApiError)) {
      enterPending(null)
      return
    }
    if (isUnknownOutcome(caught)) {
      enterPending(caught.payload.recordId)
      if (caught.payload.action !== 'exit') await verifyPending()
      return
    }
    if (caught.status === 401) return // 全局处理器回登录页
    // 409 / 404 / 422：输入保留（验收要点），面板顶部显示对应说明，用户改选后可再次提交。
    panelError.value = linkFailureMessage(caught)
  } finally {
    busy.value = false
  }
}

function linkFailureMessage(error: ApiError): string {
  if (error.status === 404) return props.account.role === 'member' ? '没有找到对应档案，请确认编号。' : '没有找到这个账号。'
  if (error.status === 409) {
    const message = error.payload.message
    if (message.includes('已停用')) return '这个教练档案已停用，不能关联。'
    if (message.includes('不是会员账号') || message.includes('不是教练账号')) return '这个账号的角色与档案类型不匹配。'
    if (message.includes('目标账号已关联')) return '该账号已关联其他档案，请改用移交。'
    return '这个档案已关联其他账号。'
  }
  return loadFailureMessage(error)
}

function enterPending(recordId: EntityId | null): void {
  pending.active = true
  pending.recordId = recordId
  pending.note = recordId === null ? 'noRecord' : 'unchecked'
  pending.phase = 'idle'
}

/** 按账号编号核实关联或移交的结果。 */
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
    // 核实到的账号关联与本次输入一致才算成功；不一致提示刷新核对（极少数竞态下的结果）。
    const matched = props.account.role === 'member'
      ? view.memberId === selected.value
      : view.coachId === selected.value
    if (!matched) {
      pending.active = false
      await invalidate()
      panelError.value = '这次操作的结果与当前选择不一致，请刷新后核对。'
      return
    }
    await applyLinkResult(view)
  } catch (caught) {
    pending.phase = 'idle'
    pending.note = caught instanceof ApiError && caught.status === 404 ? 'notFound' : 'failed'
  }
}

async function invalidate(): Promise<void> {
  await queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
  await queryClient.invalidateQueries({ queryKey: ['account', owner, props.account.id] })
  await queryClient.invalidateQueries({ queryKey: ['member-name', owner] })
}

async function applyLinkResult(updated: AccountView): Promise<void> {
  await invalidate()
  pending.active = false
  pending.phase = 'idle'
  pending.recordId = null
  panelNotice.value = `已${hasLink.value ? '移交' : '关联'} ${describeTarget(selected.value as EntityId)}。`
  // 面板回到展示态：重新拉详情，旧关联一栏显示新结果。
  selected.value = null
  await queryClient.refetchQueries({ queryKey: ['account', owner, props.account.id] })
}

function refreshAll(): void {
  void queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
}

// 目标账号变化（面板保持打开，换了账号）时重置输入与状态。
watch(() => props.account.id, () => {
  memberKeyword.value = ''
  memberResults.value = []
  memberSearchError.value = null
  manualMemberId.value = ''
  coachIdInput.value = ''
  selected.value = null
  clearMessages()
})
</script>
