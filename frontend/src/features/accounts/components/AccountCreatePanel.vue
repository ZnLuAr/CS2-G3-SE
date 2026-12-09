<template>
  <section v-if="phase === 'success' && result" ref="root" class="sheet result-block account-create" aria-label="创建账号结果">
    <!-- 面板打开后的焦点落点：列表页把面板滚入视口后聚焦这里；视觉上隐藏 -->
    <h3 class="sr-only" tabindex="-1" ref="heading">创建账号结果</h3>
    <NoticeBar variant="ok" title="已创建账号" />
    <dl class="kv">
      <dt>账号编号</dt>
      <dd class="num">{{ result.id }}</dd>
      <dt>用户名</dt>
      <dd>{{ result.username }}</dd>
      <dt>角色</dt>
      <dd>{{ roleLabel(result.role) }}</dd>
      <dt>状态</dt>
      <dd><AccountStatusBadge :active="result.isActive" /></dd>
    </dl>
    <div class="form__actions">
      <!-- 会员与教练账号要关联档案后才有业务身份，主按钮引导去关联；前台与管理员账号没有档案，主按钮回到表单。 -->
      <button v-if="linkable(result)" type="button" class="btn btn-primary" @click="emit('go-link', result.id)">去关联档案</button>
      <button type="button" class="btn" :class="linkable(result) ? 'btn-secondary' : 'btn-primary'" @click="reset">再建一个</button>
      <button type="button" class="btn btn-secondary" @click="emit('close')">完成</button>
    </div>
  </section>

  <form v-else ref="root" class="sheet form account-create" novalidate aria-label="新建账号" @submit.prevent="submit">
    <!-- 面板打开后的焦点落点：列表页把面板滚入视口后聚焦这里；视觉上隐藏 -->
    <h3 class="sr-only" tabindex="-1" ref="heading">新建账号</h3>
    <!-- 结果未知：不重发创建请求，只按后端给的账号编号核实；面板顶部提示当前进展 -->
    <NoticeBar v-if="panel" variant="warn" title="创建结果待核实">
      <p v-if="phase === 'verifying'">正在查询创建结果…</p>
      <p v-else-if="note === 'notFound'">刚刚查询过，还没有查到这次提交的结果。可以稍后再查，或返回表单。</p>
      <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      <p v-else>这次提交没有拿到账号编号，请稍后刷新账号列表核对结果。</p>
      <template #actions>
        <button v-if="note !== 'noRecord'" type="button" class="btn btn-primary" :disabled="busy" @click="verify">
          {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
        </button>
        <button v-if="note === 'noRecord'" type="button" class="btn btn-secondary" :disabled="busy" @click="refreshList">刷新列表</button>
        <button v-if="note !== 'unchecked'" type="button" class="btn btn-secondary" :disabled="busy" @click="backToForm">返回表单</button>
      </template>
    </NoticeBar>
    <NoticeBar v-else-if="formError" variant="err" role="alert">{{ formError }}</NoticeBar>
    <!-- 从待核实面板返回表单时的提醒：表单里还留着上一次的内容，原样提交可能撞上已存在的用户名 -->
    <NoticeBar v-if="formHint" variant="warn">{{ formHint }}</NoticeBar>

    <p class="form__legend">带 * 的为必填项</p>
    <FormField id="account-username" label="用户名" required hint="登录时使用，不区分大小写。" :error="errors.username">
      <template #default="{ id, invalid, required, describedby }">
        <input
          :id="id"
          v-model="username"
          class="input"
          type="text"
          name="username"
          autocomplete="off"
          maxlength="50"
          :readonly="frozen"
          :aria-invalid="invalid"
          :aria-required="required"
          :aria-describedby="describedby"
        />
      </template>
    </FormField>
    <FormField id="account-password" label="密码" required hint="6～32 位，只保存在本页，提交后不再显示。" :error="errors.password">
      <template #default="{ id, invalid, required, describedby }">
        <input
          :id="id"
          v-model="password"
          class="input"
          type="password"
          name="password"
          autocomplete="off"
          maxlength="32"
          :readonly="frozen"
          :aria-invalid="invalid"
          :aria-required="required"
          :aria-describedby="describedby"
        />
      </template>
    </FormField>
    <FormField id="account-role" label="角色" required>
      <template #default="{ id, required, describedby }">
        <select :id="id" v-model="role" class="select" name="role" :disabled="frozen" :aria-required="required" :aria-describedby="describedby">
          <option v-for="item in ACCOUNT_ROLES" :key="item.value" :value="item.value">{{ item.label }}</option>
        </select>
      </template>
    </FormField>

    <div class="form__actions">
      <button type="button" class="btn btn-secondary" :disabled="submitting" @click="emit('close')">取消</button>
      <!-- 待核实期间不提供提交：上一次提交的结果先经核实，要再次提交须先点「返回表单」。 -->
      <button v-if="!panel" type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在创建…' : '创建账号' }}</button>
    </div>
  </form>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import FormField from '../../../shared/components/FormField.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome } from '../../../shared/api/errors'
import type { EntityId } from '../../../shared/api/types'
import { isAccountView, useAccountApi, type AccountRole, type AccountView } from '../api'
import { ACCOUNT_ROLES, normalizeAccountInput, roleLabel, type AccountFormErrors } from '../validation'
import AccountStatusBadge from './AccountStatusBadge.vue'

/**
 * 页面阶段：form 填写；submitting 正在发 POST；verifying 正在按账号编号查询；pending 查询后仍无结果；
 * success 已创建。创建不生成请求编号（不在八个请求编号操作内），结果未知按后端回填的 recordId 核实。
 */
type Phase = 'form' | 'submitting' | 'verifying' | 'pending' | 'success'
/** 待核实面板里的查询说明：unchecked 还没有查询结果，notFound 查到「账号不存在」，failed 查询本身失败，noRecord 没有编号可查。 */
type Note = 'unchecked' | 'notFound' | 'failed' | 'noRecord'

const emit = defineEmits<{ close: []; 'go-link': [accountId: string] }>()

const root = ref<HTMLElement | null>(null)
const heading = ref<HTMLElement | null>(null)

/** 列表页在面板打开后调用：面板滚入视口（scroll-margin-top 预留吸顶顶栏的高度），焦点移到面板标题。表单与结果两个分支共用。 */
function focusPanel(): void {
  root.value?.scrollIntoView({ block: 'start' })
  // preventScroll：滚动对齐已由 scrollIntoView 完成，聚焦本身不再触发浏览器的最小可见滚动。
  heading.value?.focus({ preventScroll: true })
}
defineExpose({ focusPanel })

const api = useAccountApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const username = ref('')
const password = ref('')
const role = ref<AccountRole>('member')
const errors = reactive<AccountFormErrors>({})

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(username, () => { delete errors.username })
watch(password, () => { delete errors.password })
const formError = ref<string | null>(null)
const formHint = ref<string | null>(null)
const phase = ref<Phase>('form')
const panel = ref(false)
const note = ref<Note>('unchecked')
/** 结果未知时后端回填的账号编号；为 null 时核实没有编号可查。 */
const recordId = ref<EntityId | null>(null)
const result = ref<AccountView | null>(null)

const busy = computed(() => phase.value === 'submitting' || phase.value === 'verifying')
const submitting = computed(() => phase.value === 'submitting')
/** 提交期间与结果待核实期间输入冻结为原值：保证重试与首次提交用的是同一份输入；待核实期间表单只读，要再次提交须先点「返回表单」。 */
const frozen = computed(() => phase.value === 'submitting' || panel.value)

function linkable(account: AccountView): boolean {
  return account.role === 'member' || account.role === 'coach'
}

function clearErrors(): void {
  delete errors.username
  delete errors.password
  formError.value = null
}

async function submit(): Promise<void> {
  // 待核实期间不受理提交：上一次提交的结果还没有确认，改了用户名再发一次会建出第二个账号。
  if (busy.value || panel.value) return
  clearErrors()
  formHint.value = null
  const normalized = normalizeAccountInput({ username: username.value, password: password.value, role: role.value })
  // 前端校验不通过时不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  phase.value = 'submitting'
  try {
    const account = await api.createAccount(normalized.input)
    // 2xx 但响应体不是账号对象（空串、null 等）：结果按未知处理，停在待核实面板，不能带着它进成功态。
    if (!isAccountView(account)) {
      enterPanel(null)
      return
    }
    confirmed(account)
  } catch (error) {
    if (!(error instanceof ApiError)) {
      enterPanel(null)
      return
    }
    if (isUnknownOutcome(error)) {
      // 结果未知：不重发创建请求，按后端回填的账号编号核实。exit 由全局处理跳服务不可用页，这里只收尾状态。
      enterPanel(error.payload.recordId)
      if (error.payload.action !== 'exit') await verify()
      return
    }
    // 401 由全局处理器回登录页。
    if (error.status === 401) {
      phase.value = 'form'
      return
    }
    rejected(error)
  }
}

/** 明确被拒绝（422 / 403 / 409）：表单恢复可编辑，保留已填内容，密码不回显也不清空。 */
function rejected(error: ApiError): void {
  phase.value = 'form'
  if (error.status === 409) {
    formError.value = '用户名已存在，请换一个用户名。'
    return
  }
  const fields = error.status === 422 ? invalidFields(error) : []
  const inline: Array<'username' | 'password' | 'role'> = []
  for (const field of fields) {
    if (field === 'username' || field === 'password' || field === 'role') {
      errors[field] = error.payload.message
      inline.push(field)
    }
  }
  // 422 且每个字段都对得上输入框时只显示行内错误；其余情况在表单顶部显示后端说明。
  if (fields.length === 0 || inline.length !== fields.length) formError.value = error.payload.message
}

/** 进入待核实面板：recordId 是后端回填的账号编号，可能为 null。 */
function enterPanel(id: EntityId | null): void {
  recordId.value = id
  note.value = id === null ? 'noRecord' : 'unchecked'
  panel.value = true
  if (phase.value !== 'pending') phase.value = 'pending'
}

/** 按账号编号查询创建结果；结果未知后的自动核实与用户点「再查一次」都走这里。 */
async function verify(): Promise<void> {
  const id = recordId.value
  if (!id || busy.value) return
  panel.value = true
  phase.value = 'verifying'
  try {
    const account = await queryClient.fetchQuery({
      queryKey: ['account-verify', owner, id],
      queryFn: ({ signal }) => api.getAccount(id, signal),
      staleTime: 0,
      retry: false,
    })
    // 2xx 但响应体不是账号对象：这次查询不算数，按查询失败处理。
    if (!isAccountView(account)) {
      queryFailed()
      return
    }
    confirmed(account)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) {
      phase.value = 'pending'
      note.value = 'notFound'
      return
    }
    queryFailed()
  }
}

function queryFailed(): void {
  phase.value = 'pending'
  note.value = 'failed'
}

async function confirmed(account: AccountView): Promise<void> {
  // 列表与该账号详情的缓存失效：详情缓存里可能还留着「结果待核实」期间查到的旧状态。
  await queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
  await queryClient.invalidateQueries({ queryKey: ['account', owner, account.id] })
  // 密码只保存在表单内存里：进入结果态立即清空，不回显、不写任何存储。
  password.value = ''
  username.value = ''
  role.value = 'member'
  clearErrors()
  formHint.value = null
  panel.value = false
  recordId.value = null
  result.value = account
  phase.value = 'success'
}

/** 从「结果待核实」返回表单：保留已填内容（密码仍在内存里），并预告原样重试可能撞上已存在的用户名。查到 404、暂时无法查询、没有编号可查三种说明下都有这个入口。 */
function backToForm(): void {
  phase.value = 'form'
  panel.value = false
  formHint.value = '刚才的提交结果还没有确认。表单内容已保留；如果刚才的提交其实已成功，再次提交会提示用户名已存在。'
}

/** 没有编号可查时按用户要求刷新列表核对。 */
function refreshList(): void {
  void queryClient.invalidateQueries({ queryKey: ['accounts', owner] })
}

/** 「再建一个」：回到空表单。 */
function reset(): void {
  result.value = null
  panel.value = false
  phase.value = 'form'
  username.value = ''
  password.value = ''
  role.value = 'member'
  clearErrors()
  formHint.value = null
}
</script>
