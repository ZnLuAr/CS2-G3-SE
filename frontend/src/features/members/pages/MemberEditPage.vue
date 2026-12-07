<template>
  <div class="page">
    <!-- 「没有找到这名会员」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个去向互相矛盾的链接 -->
    <RouterLink v-if="!notFound" class="back" :to="detailPath">返回详情</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这名会员" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exit.to">{{ exit.label }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载会员资料…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !record"
      title="会员资料加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="record">
      <!-- 已有资料后后台刷新（数据过期后窗口重新可见、或回到本页）失败：保留下方表单与草稿，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        class="form-state"
        title="会员资料刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <form class="sheet form" novalidate aria-label="修改资料" @submit.prevent="submit">
        <NoticeBar v-if="notice" :variant="notice.variant">
          <p>{{ notice.text }}</p>
          <template v-if="notice.action" #actions>
            <RouterLink v-if="notice.action === 'back-to-list'" class="btn btn-secondary" :to="exit.to">返回会员列表</RouterLink>
            <button v-else-if="notice.action === 'load-latest'" type="button" class="btn btn-secondary" @click="loadLatest">载入最新值</button>
            <button v-else type="button" class="btn btn-secondary" :disabled="busy" @click="reconfirm()">重新确认</button>
          </template>
        </NoticeBar>

        <div class="form__context">
          <MemberPlate :id="record.id" />
          <span>{{ record.name }}</span>
        </div>
        <p class="form__legend">带 * 的为必填项</p>
        <FormField id="member-name" label="姓名" required :error="errors.name">
          <template #default="{ id, invalid, required, describedby }">
            <input
              :id="id"
              v-model="name"
              class="input"
              type="text"
              name="name"
              autocomplete="off"
              :disabled="locked"
              :aria-invalid="invalid"
              :aria-required="required"
              :aria-describedby="describedby"
            />
          </template>
        </FormField>
        <FormField id="member-phone" label="联系方式" :hint="PHONE_HINT" :error="errors.phone">
          <template #default="{ id, invalid, describedby }">
            <input
              :id="id"
              v-model="phone"
              class="input"
              type="text"
              name="phone"
              autocomplete="off"
              :disabled="locked"
              :aria-invalid="invalid"
              :aria-describedby="describedby"
            />
          </template>
        </FormField>

        <div class="form__actions">
          <button type="submit" class="btn btn-primary" :disabled="!canSave">{{ saveLabel }}</button>
        </div>
      </form>
    </template>

    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      title="放弃已修改的内容？"
      :message="confirmMessage"
      confirm-label="放弃"
      cancel-label="继续修改"
      danger
      @confirm="resolveLeave(true)"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, RouterLink, useRoute, useRouter, type RouteLocationNormalized } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import FormField from '../../../shared/components/FormField.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { isMemberView, malformedMemberView, useMemberApi, type MemberInput, type MemberView } from '../api'
import MemberPlate from '../components/MemberPlate.vue'
import { memberDetailPath } from '../listQuery'
import { clearMemberSaved, markMemberSaved } from '../savedNotice'
import { canonicalMemberInput, normalizeMemberInput, sameMemberInput, type MemberFormErrors } from '../validation'

const PHONE_HINT = '可留空，最多 32 个字符。'
const INVALID_ID_MESSAGE = '会员编号应是不以 0 开头的正整数，请从会员列表重新进入。'
/** 后端对「档案不存在」和「越权查看」统一返回 404（不泄露档案是否存在），保存时也一样。 */
const NOT_FOUND_MESSAGE = '这名会员的档案不存在，或当前账号无法查看。'
const UNSAVED_MESSAGE = '保存没有成功，修改过的内容还在，改好后请再保存。'
const CONFLICT_MESSAGE = '保存结果未能确认，这份档案刚被其他人修改。'
/** 核实没得出结论时的说明与动作（黄条 + 「重新确认」）：这次 PUT 可能已经生效，确认之前不能再保存。 */
const UNRESOLVED_MESSAGE = '暂时无法确认保存结果，请稍后点“重新确认”；确认前不能再次保存。'
/** 离开确认对话框的正文：还没发出 PUT 的草稿，离开就是丢掉；已经发出的修改，离开后页面不再跟进结果。 */
const DRAFT_LEAVE_MESSAGE = '返回后这次修改不会保存。'
const SENT_LEAVE_MESSAGE = '这次修改已经发出，返回后页面不再跟进保存结果。'
/** 已确认的离开没能走成时页面进入已保存状态的绿条说明；导航失败后换成下面那句。 */
const SAVED_MESSAGE = '资料已保存。'
/** 保存已确认但回详情的跳转没走成（守卫中止或抛错）：绿条说明，表单已是保存后的值。 */
const SAVED_STAYED_MESSAGE = '资料已保存，但没能返回详情页，可以点顶部“返回详情”。'
/** 保存已确认、按编号重读最新资料却没能取回（请求失败或响应体不是会员对象）：确认前不能再保存。 */
const RELOAD_FAILED_MESSAGE = '资料已保存，但没能取回最新资料，请稍后点“重新确认”；确认前不能再次保存。'

/**
 * 页面阶段：idle 可编辑（含被拒绝、核实后留在表单）；saving 正在发 PUT；verifying 正在按会员编号核实；
 * unresolved 核实没得出结论——这次 PUT 可能已经生效，只能「重新确认」或离开，不能再保存。
 */
type Phase = 'idle' | 'saving' | 'verifying' | 'unresolved'
/**
 * 表单顶部的提示条。action 是它附带的次按钮：back-to-list 回各自的会员列表（档案已不存在），
 * load-latest 用核实取回的最新值回填（此时 view 带着那份档案），reverify 重新核实。
 */
interface FormNotice {
  variant: 'err' | 'warn' | 'ok'
  text: string
  action: 'back-to-list' | 'load-latest' | 'reverify' | null
  view?: MemberView
}
/**
 * 一次提交的上下文，发出 PUT 时捕获：之后的核实与缓存写入只用它，不再读路由参数和表单——
 * PUT 在途时用户可能已确认离开（路由参数随之消失）或换到另一名会员的修改页，表单也可能被后台刷新回填。
 * 页面仍「拥有」这次提交（没卸载、attempt 还是它、登录账号没变）时才写详情缓存、回详情与更新界面；
 * 否则不写缓存，结果未知时让原会员的详情与列表缓存失效。
 */
interface Attempt {
  id: EntityId
  /** 详情查询键（带账号），保存成功与核实取回最新值时写回它。 */
  key: readonly unknown[]
  /** 保存确认后回去的详情路径。 */
  detailPath: string
  /** 提交值与提交时的原值（都按提交口径规范化）：核实时与服务器最新值做三方比较。 */
  sent: MemberInput
  before: MemberInput
  /**
   * 最近一次请求（PUT 或核实 GET）发出前，详情缓存的写入标记：请求返回后标记变了（写入时间或写入次数任一变化），
   * 说明期间别的查询（例如窗口重新聚焦触发的后台刷新）写过缓存，手里的这份值不再覆盖它。
   */
  snapshot: CacheWrite
}

/** 详情缓存的写入标记：最近一次写入的时间与到那时为止的写入次数（查询还不存在时都是 0）。 */
interface CacheWrite {
  at: number
  count: number
}

const api = useMemberApi()
const queryClient = useQueryClient()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以角色只在 setup 读一次。
// 账号记下 owner 放进查询键；判断页面是否仍拥有一次提交时再实时读一次（见 owns）。
const owner = auth.actor?.accountId ?? 'anonymous'
const role = auth.actor?.role

const memberId = computed<EntityId | undefined>(() => {
  const param = route.params.memberId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})
const detailPath = computed(() => (memberId.value ? memberDetailPath(memberId.value) : ''))
// 载入原值与详情页共用同一个查询键：从详情进来时直接用缓存，保存后写回缓存，详情页立刻看到新值。
const detailQueryKey = computed(() => ['member', owner, memberId.value])

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号，取消信号交给接口适配。
// 2xx 响应体先过 isMemberView：缺 name 这类形状不对的值会在这里让 fill 计算原值时抛错，按加载失败处理。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: detailQueryKey,
  queryFn: async ({ queryKey, signal }) => {
    const view = await api.getMember(queryKey[2] as EntityId, signal)
    if (!isMemberView(view)) throw malformedMemberView()
    return view
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这名会员」。
  enabled: computed(() => memberId.value !== undefined),
})

const notFound = computed(() => memberId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))
const notFoundMessage = computed(() => (memberId.value !== undefined ? NOT_FOUND_MESSAGE : INVALID_ID_MESSAGE))
/** 档案不存在时的返回入口：前台和管理员从各自的会员列表进来，回到那张列表。 */
const exit = role === 'admin' ? { label: '返回会员列表', to: '/admin/members' } : { label: '返回会员列表', to: '/front/members' }

/** 表单当前回填自哪份档案：载入的原值，或点「载入最新值」后的最新值；上下文行与脏标记都以它为准。 */
const record = ref<MemberView | null>(null)
const name = ref('')
const phone = ref('')
const errors = reactive<MemberFormErrors>({})
const phase = ref<Phase>('idle')
const notice = ref<FormNotice | null>(null)
/**
 * 用户已在离开确认里选「放弃」的那次导航：从确认到这次导航结束（成功卸载或失败复位）期间为 true，
 * 输入只读、保存按钮禁用、保存成功后不再发起回详情的跳转取代它（见 departureTarget 与 afterEach / onError）。
 */
const departing = ref(false)
/**
 * 已确认的那次离开的目标路由对象（离开守卫收到的 to）：失败复位按它认出失败属于哪一次导航——直接目标就是它，
 * 或被守卫改向后的那次导航（改向链上每一跳的 redirectedFrom 都指向它）。
 */
let departureTarget: RouteLocationNormalized | null = null
/** 保存已确认但留在页面后按编号重读最新资料：这次重读还没成功时，「重新确认」重做它而不是三方比较核实。 */
let reloadPending = false
/** 留在页面时绿条显示的说明：重读成功后仍用它（回详情被拦与已确认离开失败用不同的措辞）。 */
let reloadMessage = SAVED_MESSAGE
/** 最近一次发出的提交；结果未知后的核实（自动触发或「重新确认」）都用它比较。 */
let attempt: Attempt | null = null
// 保存成功后回详情不再弹离开确认；页面卸载、换到另一名会员或登录账号已变后迟到的响应不写缓存、不碰界面。
let leaving = false
let disposed = false

/**
 * 页面仍拥有这次提交：没卸载，没有换到另一名会员（换会员会清掉 attempt），登录账号也还是页面建立时的那一个。
 * 登录失效时接口适配先清掉会话（查询缓存一并清空），页面要等跳转登录页的导航提交才卸载；
 * 这中间迟到的成功不能再算数，否则会把上一会话的会员资料写回刚清空的缓存。
 */
function owns(current: Attempt): boolean {
  return !disposed && attempt === current && (auth.actor?.accountId ?? 'anonymous') === owner
}

/** 请求在途（保存中、核实中）：输入只读，按钮显示进行中。 */
const busy = computed(() => phase.value === 'saving' || phase.value === 'verifying')
/** 核实没得出结论：这次 PUT 可能已经生效，保存按钮禁用、输入只读，只留「重新确认」与离开。 */
const unresolved = computed(() => phase.value === 'unresolved')
/** 输入只读：请求在途、核实未得出结论，或用户已确认离开而导航还没结束。 */
const locked = computed(() => busy.value || unresolved.value || departing.value)
/** 原值按提交时的同一口径规范化（去首尾空白、空 → null），才能与输入公平比较。 */
const original = computed<MemberInput | null>(() => (record.value ? canonicalMemberInput(record.value) : null))
/** 当前输入的规范化值；不做长度校验，脏标记只看内容有没有变。 */
const current = computed(() => canonicalMemberInput({ name: name.value, phone: phone.value }))
const dirty = computed(() => original.value !== null && !sameMemberInput(current.value, original.value))
// Q1 默认值：未修改时「保存修改」禁用、不发 PUT（避免提交值等于原值时核实结论二义）；已确认离开期间同样禁用。
const canSave = computed(() => !busy.value && !unresolved.value && !departing.value && dirty.value)
const saveLabel = computed(() => (phase.value === 'saving' ? '正在保存…' : phase.value === 'verifying' ? '正在确认…' : '保存修改'))
/** 保存或核实时发现档案已不存在：表单里的修改已无处保存，返回会员列表不再确认。 */
const memberGone = computed(() => notice.value?.action === 'back-to-list')
/** 离开确认的正文按修改是否已经发出区分：保存中、核实中、核实未得出结论都算已发出。 */
const confirmMessage = computed(() => (phase.value === 'idle' ? DRAFT_LEAVE_MESSAGE : SENT_LEAVE_MESSAGE))

// 用户改动了某个字段，这个字段上的错误说明就不再对应输入内容，先清掉；表单顶部的说明留到下次提交时更新。
watch(name, () => { delete errors.name })
watch(phone, () => { delete errors.phone })

/** 用一份档案回填表单：输入框显示存储的值，原值与上下文行随它更新，脏标记回到未修改。 */
function fill(view: MemberView): void {
  record.value = view
  name.value = view.name
  phone.value = view.phone ?? ''
}

// 拿到原值后回填表单；用户已经改过内容、或正在保存与核实时，不用后来的查询结果覆盖输入。
watch(data, view => { if (view && !dirty.value && !busy.value) fill(view) }, { immediate: true })

/**
 * 路由换到另一名会员的修改页（同一条路由记录，页面实例被复用）：丢掉上一名会员的草稿、提示与提交记录，
 * 新会员的查询返回后由上面的 watch(data) 回填。在途的旧提交因 attempt 已清空，走「只让原会员的详情失效、不写缓存、不跳转」。
 * 上一名会员的提交还没得出结论时先让它的缓存失效（PUT 可能已经提交）。
 * leaving 一并复位：回详情的跳转还没完成时换会员，之后新会员的草稿仍要离开确认。
 * departing 与重读标记同样复位：已确认的离开与保存后的重读都属于上一名会员的上下文。
 * 用同步 watch：编号一变就重置，一定先于查询键切换触发的回填，否则回填会被重置清掉。
 */
function reset(): void {
  expireIfUnresolved()
  attempt = null
  record.value = null
  name.value = ''
  phone.value = ''
  clearErrors()
  notice.value = null
  phase.value = 'idle'
  leaving = false
  departing.value = false
  departureTarget = null
  reloadPending = false
}
watch(memberId, () => reset(), { flush: 'sync' })

function clearErrors(): void {
  delete errors.name
  delete errors.phone
}

/** 详情缓存最近一次写入的标记（查询还不存在时按 0）：请求发出前记一次，返回后比较。 */
function cacheWriteMark(key: readonly unknown[]): CacheWrite {
  const state = queryClient.getQueryState(key)
  return { at: state?.dataUpdatedAt ?? 0, count: state?.dataUpdateCount ?? 0 }
}

/**
 * 缓存在请求发出后有没有被写过：写入时间与写入次数只要有一个变了就是。两者都只在成功写入缓存时变化，
 * 任一变化都说明期间有别的写入，两个标记完全相同才是没被写过。同一毫秒里的第二次写入（时间相同）
 * 多数由次数显出来，系统时钟回拨后的写入（时间变小、次数变大）与缓存被清空后重建的取数（时间变新、
 * 次数重置）多数由另一个标记显出来；两个标记恰好都相同的写入认不出来——重建后的首次写入如果与快照的
 * 时间、次数都相同（例如同一毫秒里的第 1 次写入），会被当成没被写过，后果是详情缓存短暂留着较旧的值，
 * 直到下次刷新。把没被写成被写过则只是多读一次或改用失效，都是保守方向。
 */
function writtenSince(mark: CacheWrite, snapshot: CacheWrite): boolean {
  return mark.at !== snapshot.at || mark.count !== snapshot.count
}

/**
 * 让原会员的详情与列表缓存失效、不写入任何值：页面已不拥有这次提交、结果未知但 PUT 可能已经提交时用。
 * 全局 staleTime 是 30 秒，不失效的话下次进入会先显示保存前的值；查询不存在（缓存已清空）时失效什么都不做。
 * 这时页面上挂着的多半是详情页，失效会让它立刻重新取数。
 */
function expireCache(current: Attempt): void {
  void queryClient.invalidateQueries({ queryKey: current.key })
  void queryClient.invalidateQueries({ queryKey: ['members', owner] })
}

/**
 * 页面自己还订阅着原会员的详情查询时（确认离开、确认换到另一名会员、页面卸载）让原会员的缓存失效：先取消在途的读取，
 * 再做一次不触发重取的失效。只失效不取消的话，挂在页面上的查询会立刻重新取数——PUT 可能还在服务器上执行，
 * 这次读到的会是保存前的值，还会被标成新鲜（30 秒内进入详情页不再重取）。留给下一次进入详情页时取。
 */
function expireCacheOnLeave(current: Attempt): void {
  void queryClient.cancelQueries({ queryKey: current.key })
  void queryClient.invalidateQueries({ queryKey: current.key, refetchType: 'none' })
  void queryClient.invalidateQueries({ queryKey: ['members', owner] })
}

/**
 * 这次提交还没得出结论（PUT 可能已经生效）而页面上不会再有请求跟进它时，让原会员的缓存失效：
 * 确认离开、确认换到另一名会员，以及没有待回答的离开确认就卸载（核实请求在跳转途中才失败）都走这里。
 * 不重发 PUT。
 */
function expireIfUnresolved(): void {
  const current = attempt
  if (current && phase.value === 'unresolved') expireCacheOnLeave(current)
}

/**
 * 取消在途的详情查询，返回此刻缓存的写入标记：PUT 之前发出的 GET 可能在写缓存之后才返回旧值，把刚保存的档案盖掉，
 * 所以写缓存之前先取消它；取消之后才写进缓存的值，都来自比这次取消更晚发出的读取。
 */
async function settleCache(current: Attempt): Promise<CacheWrite> {
  await queryClient.cancelQueries({ queryKey: current.key })
  return cacheWriteMark(current.key)
}

/**
 * 把服务器返回的档案写进详情缓存，并让会员列表缓存失效：保存成功与核实取回最新值后都走这里。
 * 在途的详情查询已先取消（见 settleCache）。取消要等一拍，这期间页面可能已卸载（例如登录失效清理了查询缓存，
 * 或用户确认离开后又保存了一次）、换到另一名会员，或登录账号已变：页面不再拥有这次提交时不写缓存
 * （迟到的值会盖掉更新的保存，或在清理之后重建上一会话的条目），只让原会员的详情失效。
 * 请求在途期间详情缓存被别的查询写过（例如窗口重新聚焦触发的后台刷新已经读到保存后的值）时，
 * 手里的这份不覆盖它，同样只失效；列表缓存无论如何都失效（列表里显示姓名与联系方式）。
 * mark 是请求返回后取消在途查询时记下的缓存写入标记，与请求发出前记下的 snapshot 比较（见 writtenSince）。
 * 返回是否把这份值写进了详情缓存（页面仍拥有这次提交且期间没有别的写入）：留在页面回填表单时用它区分——
 * 没写进去（有竞争写入）时这份值不能当表单原值，要走按编号重读（见 staySaved）。
 */
function syncCache(view: MemberView, current: Attempt, mark: CacheWrite): boolean {
  const cached = owns(current) && !writtenSince(mark, current.snapshot)
  if (cached) queryClient.setQueryData(current.key, view)
  else void queryClient.invalidateQueries({ queryKey: current.key })
  void queryClient.invalidateQueries({ queryKey: ['members', owner] })
  return cached
}

/**
 * 核实读数返回后，详情缓存里是否有一份与它对不上的档案：请求在途期间缓存被别的查询写过，且写进去的姓名或联系方式与读数不同。
 * 写入标记只说明响应何时到达，那一次读取与核实读数在服务器上的先后客户端确定不了，两份对不上时不能拿其中任何一份下结论。
 */
function competesWith(current: Attempt, mark: CacheWrite, view: MemberView): boolean {
  if (!writtenSince(mark, current.snapshot)) return false
  const cached = queryClient.getQueryData(current.key)
  return isMemberView(cached) && !sameMemberInput(canonicalMemberInput(cached), canonicalMemberInput(view))
}

/**
 * 保存已确认后留在页面时按编号重读一次最新资料（这次读取在保存请求返回之后才发出，读到的是当前值）：
 * 保存响应没能写进详情缓存（请求在途期间有竞争写入）时，不能拿它回填表当原值——写进缓存的那份可能读得比
 * 保存早、回来得比保存晚，也可能是别人在保存之后改的，下一次只改姓名的保存会把旧联系方式一起发回去。
 * 读取期间用 phase = 'verifying'（只读、按钮「正在确认…」）；读到合法档案后照核实的写法先 settleCache 再
 * syncCache，仍拥有这次提交且读数与期间写进缓存的档案对不上时（competesWith：先后无法确定，读数同样不能
 * 当原值）不回填、进「未取回」，值相同时先后不影响结论，照常回填并显示传入的 message。
 * 重读失败（网络错误等）或响应体不是会员对象：进入 unresolved（只读、不能保存），提示重读失败并提供
 * 「重新确认」——此时它重做的是这次重读（reloadPending），而不是结果未知的三方比较核实。
 * 页面已卸载、换会员或换账号后迟到的结果不碰界面、不写缓存（owns）。
 */
async function reloadLatest(current: Attempt, message: string): Promise<void> {
  reloadPending = true
  reloadMessage = message
  phase.value = 'verifying'
  current.snapshot = cacheWriteMark(current.key)
  let view: unknown
  try {
    view = await api.getMember(current.id)
  } catch {
    // 重读自己失败只说明暂时取不回最新资料（保存已确认成功，不存在结果未知）；页面已不拥有时不再碰界面。
    if (owns(current)) reloadFailed()
    return
  }
  if (!isMemberView(view)) {
    if (owns(current)) reloadFailed()
    return
  }
  const mark = await settleCache(current)
  syncCache(view, current, mark)
  if (!owns(current)) return
  // 读数与期间写进缓存的档案对不上：两份值的先后无法确定（与核实的 competesWith 同一口径），读数不能当原值。
  if (competesWith(current, mark, view)) {
    reloadFailed()
    return
  }
  reloadPending = false
  phase.value = 'idle'
  fill(view)
  notice.value = { variant: 'ok', text: reloadMessage, action: null }
}

/** 重读没能取回最新资料：只读、不能保存，黄条提供「重新确认」（重做重读，见 reloadPending）。 */
function reloadFailed(): void {
  phase.value = 'unresolved'
  notice.value = { variant: 'warn', text: RELOAD_FAILED_MESSAGE, action: 'reverify' }
}

/**
 * 保存已确认但页面留在原地（回详情被拦，或已确认的离开导航失败后复位）：统一走这里回填表单。
 * cached 为 true（保存响应写进了详情缓存）：它就是服务器上的当前值，直接回填。
 * cached 为 false（期间有竞争写入）：改按编号重读一次再回填（见 reloadLatest；重读的读数与期间写进缓存的
 * 档案对不上时进「未取回」，同样不回填），读取期间表单保持只读。
 * message 是成功后绿条显示的说明：回详情被拦用「没能返回详情页」的措辞，已确认的离开用「资料已保存。」，
 * 后者在导航失败的复位（afterEach 或 onError）时会换成前者。
 */
async function staySaved(current: Attempt, view: MemberView, cached: boolean, message: string): Promise<void> {
  if (cached) {
    phase.value = 'idle'
    fill(view)
    notice.value = { variant: 'ok', text: message, action: null }
    return
  }
  await reloadLatest(current, message)
}

/**
 * 保存已确认：留下「资料已保存」标记后回详情；先置 leaving，离开守卫不再弹确认。
 * 换到另一名会员的确认还没回答时先按「继续修改」收掉：它会被这次回详情取代，不收的话对话框会留到回详情之后。
 * 用户已确认的离开（departing）还没结束时不再发起回详情去取代它：不留标记、不跳转、leaving 保持 false，
 * 页面直接进入已保存状态（绿条「资料已保存。」），导航成功随卸载结束；导航失败（被中止、被取代或抛错）的
 * 复位（afterEach 或 onError）后，当前提示若是 SAVED_MESSAGE 就换成 SAVED_STAYED_MESSAGE。
 * 跳转没落在详情页（守卫改向、中止或抛错）时凭留下标记时拿到的凭证清掉它，不给之后的会话留下上一次的提示，
 * 也不会清掉之后又一次保存留下的标记；页面还挂载着时恢复成「已保存、可以离开」的状态：
 * 表单显示保存后的值（不再脏），顶部用绿条说明没能返回详情。
 */
async function leaveAsSaved(current: Attempt, view: MemberView, cached: boolean): Promise<void> {
  if (departing.value) {
    // 已确认的离开优先于自动回详情：保存已确认，页面等着那次导航结束，不再发起会取代它的跳转。
    await staySaved(current, view, cached, SAVED_MESSAGE)
    return
  }
  leaving = true
  const mark = markMemberSaved(current.id)
  resolveLeave(false)
  try {
    await router.push(current.detailPath)
  } catch {
    // 跳转本身失败由路由的全局错误处理负责，这里只收拾页面状态。
  }
  const returned = router.currentRoute.value.path === current.detailPath
  if (!returned) clearMemberSaved(mark)
  if (returned || !owns(current)) return
  leaving = false
  await staySaved(current, view, cached, SAVED_STAYED_MESSAGE)
}

/** 「重新确认」按钮：上一次保存后的重读还没成功时重做重读（不发 PUT），否则做结果未知的三方比较核实。 */
function reconfirm(): void {
  const current = attempt
  if (current && reloadPending) {
    void reloadLatest(current, reloadMessage)
    return
  }
  void verify()
}

/** 后端要求回登录页（401）或退出到服务不可用页（action=exit）的错误：全局处理器已接手，页面不再提示或核实。 */
function handledGlobally(error: unknown): boolean {
  return error instanceof ApiError && (error.payload.action === 'login' || error.payload.action === 'exit')
}

async function submit(): Promise<void> {
  // 核实未得出结论时不能再保存（按钮已禁用，这里是回车等隐式提交的兜底）；Q1 默认值：未修改时不发 PUT。
  if (locked.value || !dirty.value) return
  clearErrors()
  const normalized = normalizeMemberInput({ name: name.value, phone: phone.value })
  // 前端校验不通过时只在字段下提示，不发请求。
  if (!normalized.input) {
    Object.assign(errors, normalized.errors)
    return
  }
  notice.value = null
  const id = memberId.value
  const before = original.value
  if (!id || !before) return
  // 编号、查询键、原值与提交值在发出 PUT 时一起记下，之后只用这份记录；详情缓存的写入标记也在请求发出前记下。
  const current: Attempt = {
    id,
    key: detailQueryKey.value,
    detailPath: memberDetailPath(id),
    sent: normalized.input,
    before,
    snapshot: cacheWriteMark(detailQueryKey.value),
  }
  attempt = current
  phase.value = 'saving'
  let view: unknown
  try {
    view = await api.updateMember(current.id, current.sent)
  } catch (error) {
    // 结果未知（网络错误、5xx、action=verify；接口适配之外抛出的异常同样按未知处理）：不重发 PUT，改为按会员编号取最新值比较。
    const unknown = isUnknownOutcome(error) || !(error instanceof ApiError)
    // 页面已卸载、换到另一名会员或登录账号已变：迟到的结果不再碰界面；结果未知时 PUT 可能已经提交，让原会员的缓存失效。
    if (!owns(current)) {
      if (unknown) expireCache(current)
      return
    }
    if (handledGlobally(error)) {
      phase.value = 'idle'
      return
    }
    if (unknown) {
      await verify()
      return
    }
    rejected(error)
    return
  }
  // 2xx 但响应体不是合同形状的会员对象（空响应体、形状不对）不能当作已保存：按结果未知交给核实，不写缓存、不跳转。
  if (!isMemberView(view)) {
    if (!owns(current)) {
      expireCache(current)
      return
    }
    await verify()
    return
  }
  const mark = await settleCache(current)
  const cached = syncCache(view, current, mark)
  if (!owns(current)) return
  await leaveAsSaved(current, view, cached)
}

/** 明确被拒绝（422 / 403 / 404 等）：回到可编辑状态，输入不动。422 的 fields 都对得上输入框时只显示行内错误，其余在表单顶部说明。 */
function rejected(error: ApiError): void {
  phase.value = 'idle'
  const fields = error.status === 422 ? invalidFields(error) : []
  let inline = 0
  for (const field of fields) {
    if (field === 'name' || field === 'phone') {
      errors[field] = error.payload.message
      inline += 1
    }
  }
  if (fields.length > 0 && inline === fields.length) return
  notice.value = error.status === 404
    ? { variant: 'err', text: NOT_FOUND_MESSAGE, action: 'back-to-list' }
    : { variant: 'err', text: error.payload.message, action: null }
}

/**
 * 结果未知后的核实（自动触发，或用户点「重新确认」）：按提交时记下的编号取最新值，与记下的提交值、原值比较。
 * 等于提交值视为已保存；等于原值按“没有保存”处理（保留输入、允许再保存）——这个读数不是保存没生效的证明，
 * PUT 可能仍在服务器上提交中；两者都不等说明被其他人改了。核实请求本身失败、
 * 或返回的响应体不是合同形状的会员对象时进入「未得出结论」：这次 PUT 可能已经生效，确认前不能再保存。
 * 比较只用核实读数。请求在途期间详情缓存被别的查询写过（写入标记与发出请求前记下的不一致）、
 * 且写进去的档案与读数对不上时，两份值在服务器上的先后无法由客户端确定（写入时间只说明响应何时到达，
 * 保存之前发出的后台刷新可能读得更早、回来得更晚）：自动再读一次，以第二次的读数为准——它在前一份读取和核实读数都返回之后才发出。
 * 第二次读数等于提交值时视为已保存（PUT 之后读到了提交值）；不是提交值、又与之后写进缓存的档案对不上时不再继续读，
 * 进入「未得出结论」。两份值相同时先后不影响结论，不读第二次。
 */
async function verify(): Promise<void> {
  const current = attempt
  if (!current || phase.value === 'verifying') return
  phase.value = 'verifying'
  for (let round = 0; round < 2; round += 1) {
    // 核实请求发出前详情缓存的写入标记：返回后变了说明期间被别的查询写过，核实取回的值不覆盖它。
    current.snapshot = cacheWriteMark(current.key)
    let view: unknown
    try {
      view = await api.getMember(current.id)
    } catch (error) {
      // 被明确拒绝（404 档案已不存在、403 无权查看、401 要回登录页）：服务器已经给了结论。
      const explicit = error instanceof ApiError && error.status !== null && error.status < 500
      // 页面已卸载、换到另一名会员或登录账号已变：不再碰界面；核实请求自己失败时 PUT 是否生效仍未知，让原会员的缓存失效。
      if (!owns(current)) {
        if (!explicit) expireCache(current)
        return
      }
      if (handledGlobally(error)) {
        phase.value = 'idle'
        return
      }
      if (explicit) {
        rejected(error)
        return
      }
      // 网络错误、5xx、适配之外的异常都说明暂时无法确认，不发第二次 PUT。
      verifyFailed()
      return
    }
    // 没法比较的响应体不进缓存，也不拿去回填表单。
    if (!isMemberView(view)) {
      if (!owns(current)) {
        expireCache(current)
        return
      }
      verifyFailed()
      return
    }
    const mark = await settleCache(current)
    // 页面已卸载、换到另一名会员或登录账号已变（用户在核实期间确认离开）：不再读第二次，只让原会员的缓存失效，到此为止。
    if (!owns(current)) {
      syncCache(view, current, mark)
      return
    }
    // 读数与请求在途期间写进缓存的档案对不上，先后无法确定：再读一次（round 为 0 时）；第二次仍对不上且读数不是提交值时进「未得出结论」。
    const contested = competesWith(current, mark, view)
    if (contested && round === 0) continue
    const latest = canonicalMemberInput(view)
    if (sameMemberInput(latest, current.sent)) {
      const cached = syncCache(view, current, mark)
      await leaveAsSaved(current, view, cached)
      return
    }
    // 服务器上现在就是这份值（等于原值，或被别人改了）：同样先取消在途查询再写进详情缓存（缓存已被写过时只失效不覆盖）。
    syncCache(view, current, mark)
    if (contested) {
      verifyFailed()
      return
    }
    phase.value = 'idle'
    notice.value = sameMemberInput(latest, current.before)
      ? { variant: 'err', text: UNSAVED_MESSAGE, action: null }
      : { variant: 'warn', text: CONFLICT_MESSAGE, action: 'load-latest', view }
    return
  }
}

/** 核实没能得出结论（请求失败或响应体不是会员对象）：进入「未得出结论」态，黄条提示并提供「重新确认」；这次 PUT 可能已经生效，确认前不能再发。 */
function verifyFailed(): void {
  phase.value = 'unresolved'
  notice.value = { variant: 'warn', text: UNRESOLVED_MESSAGE, action: 'reverify' }
}

/**
 * 「载入最新值」：用核实取回的档案回填表单，原值随它更新，提示条清掉；不发请求。
 * 提示里的快照是核实那一刻的值，提示出现后详情缓存可能已被后台刷新更新（例如带回了别人刚改的值）：
 * 缓存里是会员档案就用缓存里那份，照快照回填再保存会把快照之后的变化覆盖回去。
 */
function loadLatest(): void {
  const snapshot = notice.value?.view
  if (!snapshot) return
  const cached = attempt ? queryClient.getQueryData(attempt.key) : undefined
  clearErrors()
  notice.value = null
  fill(isMemberView(cached) ? cached : snapshot)
}

/**
 * 站内导航与刷新 / 关闭共用的「不需要拦截」判定：保存已确认回详情（leaving）、档案已不存在（memberGone）
 * 或表单干净且空闲（不脏且阶段为 idle）时，离开守卫直接放行，卸载不拦。
 */
function noLeaveGuard(): boolean {
  return leaving || memberGone.value || (!dirty.value && phase.value === 'idle')
}

// 离开确认：有未保存修改时用对话框询问；保存成功后的跳转与档案不存在时的返回不询问。
const confirming = ref(false)
let leaveResolver: ((leave: boolean) => void) | null = null
/** 当前离开确认对应的那次导航的目标路由对象，用户确认「放弃」时记给 departureTarget。 */
let pendingTarget: RouteLocationNormalized | null = null

onBeforeRouteLeave((to) => {
  if (noLeaveGuard()) return true
  // 全局的登录失效跳转与服务不可用页直接放行：页面已经把这类错误交给全局处理，草稿守卫不能把跳转拦下来。
  if (to.name === 'login' || to.name === 'unavailable') return true
  // Q4 默认值：保存中与核实中也弹确认（修改资料没有待核实记录，放行会丢掉核实机会）；核实未得出结论时同样确认。
  // 改为直接放行时在这里加 `if (busy.value || unresolved.value) return true`。
  // 已确认的离开被全局守卫改向（如首页按角色改向）：改向后的这次导航是它的延续，用户已经确认过离开，
  // 不再问第二遍，直接放行。目标对象保持为最初确认的那次离开的目标——改向链上每一跳的 redirectedFrom
  // 都指向它（不是上一跳），isConfirmedDeparture 靠它认出整条链；换成改向后的路由反而会让第二跳对不上。
  if (departing.value && to.redirectedFrom === departureTarget) {
    return true
  }
  // 上一次还没回答的离开请求按「继续修改」处理，只保留最新的一次；已确认的那次离开也随之作废（新导航开始）。
  departing.value = false
  resolveLeave(false)
  pendingTarget = to
  confirming.value = true
  return new Promise<boolean>(resolve => { leaveResolver = resolve })
})

// 换到另一名会员的修改页（同一条路由记录，页面实例复用，离开守卫不会触发）：上一名会员的草稿不能带到新会员那里，
// 判定与对话框同离开——保存已确认（leaving）或档案已不存在时直接放行，不脏且空闲也放行，其余先确认；
// 放行或确认「放弃」后由 watch(memberId) 重置表单。
onBeforeRouteUpdate((to, from) => {
  if (to.params.memberId === from.params.memberId) return true
  if (noLeaveGuard()) return true
  // 同离开守卫：已确认的离开被守卫改向后的那次导航沿用确认、不问第二遍，目标对象保持为最初确认的目标。
  if (departing.value && to.redirectedFrom === departureTarget) {
    return true
  }
  // 上一次还没回答的确认按「继续修改」收掉，已确认的那次离开作废，只保留最新的一次。
  departing.value = false
  resolveLeave(false)
  pendingTarget = to
  confirming.value = true
  return new Promise<boolean>(resolve => { leaveResolver = resolve })
})

/**
 * 结束一次离开确认：leave 为 true 是用户确认离开（放弃），此时置起 departing 直到这次导航结束。
 * 核实未得出结论时确认离开要顺手让原会员的缓存失效——PUT 可能已经提交，而页面上没有在途请求再替它做这件事
 * （同样的失败若在离开后才到，会由核实的不拥有分支失效）；只打开又关掉对话框不失效。不重发 PUT。
 * onBeforeUnmount 里那次调用确认的是一次还没提交的导航，页面都要卸载了，不算已确认的离开。
 */
function resolveLeave(leave: boolean): void {
  confirming.value = false
  const resolve = leaveResolver
  leaveResolver = null
  if (leave && resolve && !disposed) {
    departing.value = true
    departureTarget = pendingTarget
  }
  if (leave) expireIfUnresolved()
  resolve?.(leave)
}

// 对话框被关闭（Esc、点遮罩、「继续修改」）都视为不离开。
watch(confirming, open => { if (!open) resolveLeave(false) })

/** 已确认的离开以失败收场而页面还在：结束 departing，表单回到由阶段决定的可编辑状态；保存确认后的绿条若是「资料已保存。」，换成「没能返回详情页」的措辞。 */
function endDeparture(): void {
  departing.value = false
  if (notice.value?.text === SAVED_MESSAGE) notice.value = { variant: 'ok', text: SAVED_STAYED_MESSAGE, action: null }
}

/**
 * 这次导航是不是已确认的那次离开：直接目标就是它，或者它是被守卫改向后的那次——改向后的导航从离开守卫
 * 重新跑一遍、可能以失败或抛错收场，而它自己的 `redirectedFrom` 指向原目标（Vue Router 4.6.4 的
 * `pushWithRedirect` 递归时把最初目标一路传给改向链上的每一跳，不是上一跳）。原目标自己因改向产生的
 * 失败不上报给这两个回调，需要复位的是改向后的那次。
 */
function isConfirmedDeparture(to: RouteLocationNormalized): boolean {
  return to === departureTarget || to.redirectedFrom === departureTarget
}

/**
 * 已确认的离开以失败收场而页面还在时的复位：导航被中止、被别的导航取代走 afterEach；导航抛错
 * （守卫或路由组件加载抛出异常）不经过 afterEach，由 router.onError 复位。两处都只按目标路由对象识别
 * （isConfirmedDeparture：直接目标，或改向链上任一跳——其 `redirectedFrom` 指向它）；from 是发起这次
 * 导航时的当前路由，已确认的离开没结束前它始终是修改页路由，不参与识别——同一路径先后两次确认离开时，
 * 较早那次被取代后的失败上报不能误清最新一次。
 * 导航成功不进这两个回调，随页面卸载清理。
 */
const removeAfterEach = router.afterEach((to, _from, failure) => {
  if (!failure || !departing.value || !isConfirmedDeparture(to)) return
  endDeparture()
})

const removeOnError = router.onError((_error, to) => {
  if (!departing.value || !isConfirmedDeparture(to)) return
  endDeparture()
})

/**
 * 刷新或关闭标签页（beforeunload）要不要拦：判定与站内离开守卫同源（noLeaveGuard），另加一条——
 * 用户已在离开确认里选「放弃」（departing）后导航在途时不再拦。与站内守卫的差别：守卫在 departing
 * 为真时还要认这次导航是不是已确认的那次（改向链上的延续放行，别的新导航先作废旧确认再重新问），
 * 刷新与关闭没有导航对象可认，一律不拦。
 */
function needsUnloadGuard(): boolean {
  return !noLeaveGuard() && !departing.value
}

/** beforeunload 的监听：需要拦时取消事件并给 returnValue 赋值（Chromium 与 Firefox 的既有写法都要），确认框由浏览器自己显示，页面不加自定义文案。 */
function handleBeforeUnload(event: BeforeUnloadEvent): void {
  if (!needsUnloadGuard()) return
  event.preventDefault()
  event.returnValue = ''
}

onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))

onBeforeUnmount(() => {
  removeAfterEach()
  removeOnError()
  window.removeEventListener('beforeunload', handleBeforeUnload)
  disposed = true
  departing.value = false
  if (leaveResolver) resolveLeave(true)
  else expireIfUnresolved()
})
</script>
