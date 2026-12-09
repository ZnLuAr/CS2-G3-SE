<template>
  <div class="page">
    <!-- 「没有找到这条规则」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个去向互相矛盾的链接 -->
    <RouterLink v-if="!notFound" class="back" :to="GIFT_RULES_PATH">返回赠卡规则列表</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这条赠卡规则" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="GIFT_RULES_PATH">返回赠卡规则列表</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载赠卡规则详情…" />
    <!-- 还没有资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      :title="forbidden ? '没有权限查看赠卡规则' : '赠卡规则详情加载失败'"
      :message="forbidden ? '赠卡规则管理只对管理员开放。' : loadFailureMessage(error)"
      :retryable="!forbidden"
      retry-label="重试"
      @retry="refetch()"
    >
      <template v-if="forbidden" #actions>
        <RouterLink class="btn btn-secondary" :to="roleHome.admin">返回首页</RouterLink>
      </template>
    </ErrorState>
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="赠卡规则详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="statusNotice" :variant="statusNotice.variant" :title="statusNotice.title">
        <p>{{ statusNotice.text }}</p>
      </NoticeBar>
      <!-- 启停结果未知的待核实面板：核对只按编号重读详情，不重发变更请求 -->
      <NoticeBar v-if="panel" variant="warn" title="启用状态待核实">
        <p>上次变更没有收到明确结果。核对只查询这条规则的详情，不会重复提交。</p>
        <p v-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>

      <section class="detail-block" aria-label="赠卡规则条款">
        <div class="detail-grid gift-detail-grid">
          <div class="sheet detail detail--stack">
            <div class="product-identity">
              <h2 class="product-identity__name">赠卡规则</h2>
              <p class="product-identity__meta">
                <span class="badge" :class="data.isActive ? 'badge-ok' : 'badge-off'">{{ data.isActive ? '启用中' : '已停用' }}</span>
                <span class="product-identity__id">编号 <span class="num">{{ data.id }}</span> · 版本 <span class="num">{{ data.version }}</span></span>
              </p>
            </div>
            <dl class="kv">
              <dt>触发课包产品</dt>
              <dd>
                <RouterLink class="name" :to="productDetailPath('lesson-package', data.triggerProductId)">{{ triggerName }}</RouterLink>
              </dd>
              <dt>奖励期限卡产品</dt>
              <dd>
                <RouterLink class="name" :to="productDetailPath('gym-card', data.rewardGymCardProductId)">{{ rewardName }}</RouterLink>
              </dd>
              <dt>奖励条款</dt>
              <dd>购买触发课包时附赠 {{ giftTermsText(data) }}</dd>
              <dt>创建时间</dt>
              <dd class="num">{{ formatDateTime(data.createdAt) || '—' }}</dd>
              <dt>更新时间</dt>
              <dd class="num">{{ formatDateTime(data.updatedAt) || '—' }}</dd>
            </dl>
            <p class="footnote">激活策略{{ giftPolicyLabel(data.activationPolicy) === '立即生效' ? '：赠卡从购买当天起算有效期。' : '：赠卡接在会员现有期限卡之后生效。' }}</p>
          </div>
          <div class="sheet detail product-actions-panel">
            <div class="gift-actions-panel">
              <GiftRuleStatusActions :view="data" :busy="busy || panel" @set-active="changeActive" />
              <p class="footnote gift-actions-note">替换会沿这个课包建立新版本；只有最新版本能替换。</p>
            </div>
          </div>
        </div>
      </section>

      <div class="form__actions">
        <RouterLink class="btn" :class="panel ? 'btn-secondary' : 'btn-primary'" :to="replacePath">替换出新版本</RouterLink>
        <button v-if="panel" type="button" class="btn btn-primary" :disabled="busy" @click="verify">
          {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
        </button>
        <RouterLink v-if="panel" class="btn btn-secondary" :to="GIFT_RULES_PATH">返回规则列表</RouterLink>
      </div>

      <!-- 历史版本：同一课包的全部版本各占一行，当前版本高亮，点击进对应详情 -->
      <section class="detail-block gift-history" aria-label="历史版本">
        <h2 class="gift-history__title">这个课包的版本记录</h2>
        <LoadingState v-if="historyLoading" message="正在加载版本记录…" />
        <p v-else-if="historyError" class="footnote">版本记录暂时无法加载，规则详情不受影响。</p>
        <div v-else-if="history" class="sheet">
          <table class="data gift-history-table">
            <thead>
              <tr>
                <th scope="col">版本</th>
                <th scope="col">奖励条款</th>
                <th scope="col">状态</th>
                <th scope="col">创建时间</th>
                <th scope="col">操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in history" :key="row.id" :class="{ 'gift-history__current': row.id === data.id }">
                <td class="num">{{ row.version }}</td>
                <td data-label="奖励条款">{{ giftTermsText(row) }}</td>
                <td data-label="状态"><span class="badge" :class="row.isActive ? 'badge-ok' : 'badge-off'">{{ row.isActive ? '启用中' : '已停用' }}</span></td>
                <td class="num" data-label="创建时间">{{ formatDateTime(row.createdAt) || '—' }}</td>
                <td data-label="操作">
                  <span v-if="row.id === data.id" class="gift-history__here">本版本</span>
                  <RouterLink v-else class="btn btn-secondary" :to="giftRuleDetailPath(row.id)">详情</RouterLink>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <p class="footnote">时间按浏览器时区显示。产品名称来自产品列表，目录未收录的编号直接显示编号。</p>

      <!-- 详情页不拦离开：面板自身带「返回规则列表」，核对也可以稍后从列表回来再做 -->
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../../shared/api/types'
import { roleHome } from '../../../../shared/navigation'
import { formatDateTime } from '../../../../shared/format'
import { productDetailPath } from '../../listQuery'
import { GIFT_RULES_PATH, giftRuleDetailPath, giftRuleReplacePath } from '../listQuery'
import {
  giftPolicyLabel, giftTermsText, isGiftRulePage, isGiftRuleView, malformedGiftRuleView,
  useGiftRulesApi, useProductDirectory, type GiftRuleView,
} from '../api'
import GiftRuleStatusActions from '../components/GiftRuleStatusActions.vue'

/**
 * 页面阶段：idle 正常展示；acting 正在发启停请求；verifying 正在按编号重读详情核对；pending 核对没得出结论。
 * 核对只读不写：启用状态与目标值一致按成功处理；不一致退出面板显示当前状态（再次点击启停是用户的新操作）。
 */
type Phase = 'idle' | 'acting' | 'verifying' | 'pending'
/** 待核实面板的说明：unchecked 还没有核对结果；failed 查询本身失败。 */
type Note = 'unchecked' | 'failed'

const api = useGiftRulesApi()
const route = useRoute()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

const ruleId = computed<EntityId | undefined>(() => {
  const param = route.params.ruleId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// 详情查询带账号；写操作成功后写回同一键，替换页保存成功也写回新编号的键。
const detailQueryKey = computed(() => ['gift-rules', owner, 'detail', ruleId.value])
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: detailQueryKey,
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[3] as EntityId
    const view = await api.getGiftRule(id, signal)
    if (!isGiftRuleView(view)) throw malformedGiftRuleView()
    return view
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这条赠卡规则」。
  enabled: computed(() => ruleId.value !== undefined),
})

/** 历史版本：详情拿到触发课包后，按它查同一课包的全部版本，按版本号倒序展示。 */
const historyQuery = useQuery({
  queryKey: computed(() => ['gift-rules', owner, 'list', { triggerProductId: data.value?.triggerProductId }]),
  queryFn: async ({ queryKey, signal }) => {
    const query = queryKey[3] as { triggerProductId: EntityId }
    const page = await api.listGiftRules({ page: 1, pageSize: 100, triggerProductId: query.triggerProductId }, signal)
    if (!isGiftRulePage(page)) throw malformedGiftRuleView()
    return [...page.items].sort((left, right) => right.version - left.version)
  },
  enabled: computed(() => data.value !== undefined),
})
const history = historyQuery.data
const historyLoading = historyQuery.isPending
const historyError = historyQuery.isError

const notFound = computed(() => ruleId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))
const notFoundMessage = computed(() => (ruleId.value !== undefined
  ? '这条赠卡规则不存在或已不可见，请从赠卡规则列表重新进入。'
  : '规则编号应是不以 0 开头的正整数，请从赠卡规则列表重新进入。'))
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)

/** 产品名称从产品目录聚合；失败或未收录时降级显示编号。 */
const { products: directory } = useProductDirectory()
const triggerName = computed(() => directory.value.get(data.value?.triggerProductId ?? '')?.name ?? `编号 ${data.value?.triggerProductId ?? ''}`)
const rewardName = computed(() => directory.value.get(data.value?.rewardGymCardProductId ?? '')?.name ?? `编号 ${data.value?.rewardGymCardProductId ?? ''}`)

const replacePath = computed(() => (ruleId.value ? giftRuleReplacePath(ruleId.value) : GIFT_RULES_PATH))

const phase = ref<Phase>('idle')
const note = ref<Note>('unchecked')
const panel = ref(false)
/** 结果未知的启停动作：核对与「再查一次」都按它读目标值。 */
let pendingActive: { ruleId: EntityId; active: boolean } | null = null

const busy = computed(() => phase.value === 'acting' || phase.value === 'verifying')

/** 启停动作后的提示条：成功句式取一，409 保留原状态并显示后端原句；核对不一致给警示条。 */
const statusNotice = ref<{ variant: 'ok' | 'warn' | 'err'; title?: string; text: string } | null>(null)

/**
 * 版本记录里其他版本的「详情」指向同一条路由，路由参数变化时本组件被复用：上一条规则的提示与
 * 待核实面板说的是旧编号，随编号变化清掉，页面上的说明只对应当前显示的规则；在途的核对或启停
 * 请求回来时编号已变，迟到结果只写缓存，不写新规则页面的提示与面板。
 */
watch(ruleId, () => {
  statusNotice.value = null
  panel.value = false
  phase.value = 'idle'
  note.value = 'unchecked'
  pendingActive = null
})

/** 确认对话框确认后的启停：成功写缓存与提示；409 保留原状态并显示后端原句；结果未知进待核实面板。 */
async function changeActive(active: boolean): Promise<void> {
  const id = ruleId.value
  const view = data.value
  if (!id || !view || busy.value) return
  statusNotice.value = null
  const current = { ruleId: id, active }
  pendingActive = current
  phase.value = 'acting'
  try {
    const result = await api.setGiftRuleActive(id, active)
    if (!isGiftRuleView(result)) {
      // 2xx 但形状不对：结果按未知处理，自动按编号重读核对一次；编号已变时不在新规则的页面上开面板。
      if (ruleId.value !== id) return
      enterPanel()
      await verify()
      return
    }
    // 成功结果先落缓存并失效规则查询（对发起时的那条规则生效）；提示与按钮状态只在仍显示这条规则时写。
    succeeded(current, result)
  } catch (error) {
    // 接口适配之外抛出的异常同样按结果未知处理；401 与 action=exit 已交给全局处理。
    if (ruleId.value !== id) return
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      enterPanel()
      // 服务端自己答出的 503 verify 一定带 recordId（路径里的规则编号），自动核对一次；
      // 网络错误与无体的 5xx 拿不到结论依据，停在面板由用户点「再查一次」。
      if (error.payload.action === 'verify' && error.status !== 401) await verify()
      return
    }
    // 409（该课包已有启用的版本、停售课包不能启用等）：保留原状态，红条显示后端原句。
    phase.value = 'idle'
    statusNotice.value = { variant: 'err', title: '变更被拒绝', text: error.payload.message }
  }
}

/** 启停成功：写详情缓存、失效本账号的规则查询，提示条按动作取句式；编号已变时只落缓存不写提示。 */
function succeeded(current: { ruleId: EntityId; active: boolean }, view: GiftRuleView): void {
  queryClient.setQueryData(['gift-rules', owner, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['gift-rules', owner] })
  if (ruleId.value !== current.ruleId) return
  phase.value = 'idle'
  statusNotice.value = { variant: 'ok', text: view.isActive ? '这条规则已启用。' : '这条规则已停用。' }
}

/** 进入待核实面板：只按编号重读详情，不重发变更请求。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
}

/**
 * 按编号重读详情核对（503 verify 后自动触发，或用户点「再查一次」）：启用状态与目标值一致按成功处理
 * （写缓存与成功提示，不声称是这次提交建立的——读数只说明当前状态）；不一致退出面板回到正常态，
 * 徽标显示读到的现状并给警示条说明上次变更没有确认生效，用户再点启停按钮是新的一次操作。
 * 核对失败停在面板，可稍后再查。
 */
async function verify(): Promise<void> {
  const current = pendingActive
  if (!current || phase.value === 'verifying') return
  phase.value = 'verifying'
  try {
    const view = await api.getGiftRule(current.ruleId)
    // 核对回来时路由编号可能已经变了（在途时点了版本记录里的其他版本）：迟到结果只写缓存，不写新规则页面的提示与面板。
    const onOrigin = () => ruleId.value === current.ruleId
    if (!isGiftRuleView(view)) {
      if (onOrigin()) verifyFailed()
      return
    }
    if (view.isActive !== current.active) {
      if (onOrigin()) {
        // 状态与目标不一致：不写缓存，退出面板显示现状，用警示条说明上一次变更没有确认生效，由用户决定是否再操作。
        phase.value = 'idle'
        panel.value = false
        statusNotice.value = {
          variant: 'warn',
          title: '启用状态待确认',
          text: '上次变更没有确认生效：查到的当前状态与要变更的目标不一致，已显示当前状态，可以重新操作。',
        }
      }
      return
    }
    succeeded(current, view)
    if (onOrigin()) panel.value = false
  } catch {
    if (ruleId.value === current.ruleId) verifyFailed()
  }
}

function verifyFailed(): void {
  phase.value = 'pending'
  note.value = 'failed'
}
</script>
