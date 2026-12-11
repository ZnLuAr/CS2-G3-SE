<template>
  <div class="page">
    <!-- 「没有找到这个产品」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个去向互相矛盾的链接 -->
    <RouterLink v-if="!notFound" class="back" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这个产品" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载产品详情…" />
    <!-- 还没有资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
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
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="产品详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <NoticeBar v-if="statusNotice" :variant="statusNotice.variant" :title="statusNotice.title">
        <p>{{ statusNotice.text }}</p>
      </NoticeBar>
      <!-- 启停结果未知的待核实面板：核对只按编号重读详情，不重发变更请求 -->
      <NoticeBar v-if="panel" variant="warn" :title="panelLabel">
        <p>上次变更没有收到明确结果。核对只查询这个产品的详情，不会重复提交。</p>
        <p v-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
      </NoticeBar>

      <section class="detail-block" aria-label="产品条款">
        <div class="detail-grid product-detail-grid">
          <div class="sheet detail detail--stack">
            <div class="product-identity">
              <h2 class="product-identity__name">{{ data.name }}</h2>
              <p class="product-identity__meta">
                <span class="badge badge-muted">{{ productKindLabel(data) }}</span>
                <span class="product-identity__id">编号 <span class="num">{{ data.id }}</span></span>
              </p>
            </div>
            <dl class="kv">
              <dt>价格</dt>
              <dd class="num">{{ data.price }}</dd>
              <dt>条款</dt>
              <dd>{{ productTermsText(data) }}</dd>
              <dt>销售状态</dt>
              <dd><span class="badge" :class="data.isSaleEnabled ? 'badge-ok' : 'badge-off'">{{ data.isSaleEnabled ? '销售中' : '已停售' }}</span></dd>
              <template v-if="'isGiftEnabled' in data">
                <dt>赠送状态</dt>
                <dd><span class="badge" :class="data.isGiftEnabled ? 'badge-ok' : 'badge-off'">{{ data.isGiftEnabled ? '可赠送' : '已停赠送' }}</span></dd>
              </template>
              <dt>创建时间</dt>
              <dd class="num">{{ formatDateTime(data.createdAt) || '—' }}</dd>
              <dt>更新时间</dt>
              <dd class="num">{{ formatDateTime(data.updatedAt) || '—' }}</dd>
            </dl>
          </div>
          <div class="sheet detail product-actions-panel">
            <ProductStatusActions :view="data" :busy="busy || panel" @sale-enabled="changeSale" @gift-enabled="changeGift" />
          </div>
        </div>
      </section>

      <div class="form__actions">
        <RouterLink class="btn" :class="panel ? 'btn-secondary' : 'btn-primary'" :to="editPath">修改条款</RouterLink>
        <button v-if="panel" type="button" class="btn btn-primary" :disabled="busy" @click="verify">
          {{ phase === 'verifying' ? '正在查询…' : '再查一次' }}
        </button>
        <RouterLink v-if="panel" class="btn btn-secondary" :to="ADMIN_PRODUCTS_PATH">返回产品列表</RouterLink>
      </div>
      <p class="footnote">时间按浏览器时区显示。停售的产品不再出现在可销售产品里；已售出的卡和课包不受影响。</p>
    </template>

    <!-- 详情页不拦离开：面板自身带「返回产品列表」，核对也可以稍后从列表回来再做 -->
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { roleHome } from '../../../shared/navigation'
import { formatDateTime } from '../../../shared/format'
import {
  isGymCardProductView, isLessonPackageProductView,
  malformedProductView, productKindLabel, productTermsText, useProductsApi,
  type DurationGymCardProductView, type GymCardProductView, type LessonPackageProductView,
} from '../api'
import ProductStatusActions from '../components/ProductStatusActions.vue'
import { ADMIN_PRODUCTS_PATH, productEditPath } from '../listQuery'

/**
 * 页面阶段：idle 正常展示；acting 正在发启停请求；verifying 正在按编号重读详情核对；pending 核对没得出结论。
 * 核对只读不写：开关与目标值一致按成功处理；不一致退出面板显示当前状态（再次点击启停是用户的新操作）。
 */
type Phase = 'idle' | 'acting' | 'verifying' | 'pending'
/** 待核实面板的说明：unchecked 还没有核对结果；failed 查询本身失败。 */
type Note = 'unchecked' | 'failed'

/** 一次启停操作的上下文：发出请求时记下动作、目标值与路径编号，核对只对它进行。 */
interface PendingToggle {
  /** sale 或 gift；gift 只出现在期限卡上。 */
  action: 'sale' | 'gift'
  enabled: boolean
  productId: EntityId
  type: 'gym-card' | 'lesson-package'
}

const api = useProductsApi()
const route = useRoute()
const queryClient = useQueryClient()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页，所以账号只在 setup 读一次。
const { auth } = useAppContext()
const owner = auth.actor?.accountId ?? 'anonymous'

/** 类别段决定查询域：gym-card 查卡产品接口，lesson-package 查课包接口。 */
const productType = computed(() => (route.path.startsWith('/admin/products/lesson-package/') ? 'lesson-package' : 'gym-card'))
const productId = computed<EntityId | undefined>(() => {
  const param = route.params.productId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// 详情查询带账号；写操作成功后写回同一键，修改页保存成功也写回这里。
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
  // 编号不合法时根本不发请求，页面直接显示「没有找到这个产品」。
  enabled: computed(() => productId.value !== undefined),
})

const notFound = computed(() => productId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))
const notFoundMessage = computed(() => (productId.value !== undefined
  ? '这个产品不存在或已停售（前台不可见），请从产品列表重新进入。'
  : '产品编号应是不以 0 开头的正整数，请从产品列表重新进入。'))
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)

const phase = ref<Phase>('idle')
const note = ref<Note>('unchecked')
const panel = ref(false)
/** 结果未知的启停动作；核对与「再查一次」都按它读目标值。 */
let pendingToggle: PendingToggle | null = null

const busy = computed(() => phase.value === 'acting' || phase.value === 'verifying')
/** 详情页正常态「修改条款」是本页主按钮；待核实面板出现时它降为次按钮，「再查一次」成为本页主按钮。 */
const editPath = computed(() => (productId.value ? productEditPath(productType.value, productId.value) : ADMIN_PRODUCTS_PATH))

/** 启停动作后的提示条：成功句式按动作取一，409 保留原状态并显示后端原句；核对不一致给警示条。 */
const statusNotice = ref<{ variant: 'ok' | 'warn' | 'err'; title?: string; text: string } | null>(null)

const panelLabel = computed(() => {
  if (!pendingToggle) return '变更结果待核实'
  return `${pendingToggle.action === 'sale' ? '销售状态' : '赠送状态'}待核实`
})

function toggleNotice(view: GymCardProductView | LessonPackageProductView, action: 'sale' | 'gift', name: string): { variant: 'ok' | 'warn' | 'err'; title?: string; text: string } {
  if (action === 'sale') {
    return { variant: 'ok', text: view.isSaleEnabled ? `${name}已恢复销售。` : `${name}已停售。` }
  }
  const duration = view as DurationGymCardProductView
  return { variant: 'ok', text: duration.isGiftEnabled ? `${name}的赠送状态已恢复。` : `${name}的赠送状态已停用。` }
}

async function changeSale(enabled: boolean): Promise<void> {
  await toggle({ action: 'sale', enabled })
}

async function changeGift(enabled: boolean): Promise<void> {
  await toggle({ action: 'gift', enabled })
}

/** 确认对话框确认后的启停：成功写缓存与提示；409 保留原状态并显示后端原句；结果未知进待核实面板。 */
async function toggle(request: { action: 'sale' | 'gift'; enabled: boolean }): Promise<void> {
  const id = productId.value
  const view = data.value
  if (!id || !view || busy.value) return
  statusNotice.value = null
  const current: PendingToggle = { action: request.action, enabled: request.enabled, productId: id, type: productType.value }
  pendingToggle = current
  phase.value = 'acting'
  try {
    const result = current.type === 'lesson-package'
      ? await api.setLessonPackageProductSaleEnabled(id, { enabled: current.enabled })
      : current.action === 'sale'
        ? await api.setGymCardProductSaleEnabled(id, { enabled: current.enabled })
        : await api.setGymCardProductGiftEnabled(id, { enabled: current.enabled })
    const valid = current.type === 'gym-card' ? isGymCardProductView(result) : isLessonPackageProductView(result)
    // 页面已换到另一条产品后结论才到：只处理缓存，不碰界面（面板与提示条属于上一条产品）。
    // 读到的结果有效时按原产品的键写进缓存并失效产品查询；形状不对按结果未知处理，让原产品的详情失效。
    if (!owns(current)) {
      if (valid) {
        queryClient.setQueryData(['products', owner, current.type, 'detail', result.id], result)
        void queryClient.invalidateQueries({ queryKey: ['products', owner] })
      } else expireToggle(current)
      return
    }
    if (!valid) {
      // 2xx 但形状不对：结果按未知处理，自动按编号重读核对一次。
      enterPanel()
      await verify()
      return
    }
    succeeded(current, result)
  } catch (error) {
    // 页面已换到另一条产品后结论才到：不进面板、不核对；服务器没有给出明确结论时变更可能已经生效，只让原产品的详情缓存失效。
    if (!owns(current)) {
      if (!(error instanceof ApiError) || isUnknownOutcome(error)) expireToggle(current)
      return
    }
    // 接口适配之外抛出的异常同样按结果未知处理；401 与 action=exit 已交给全局处理。
    if (!(error instanceof ApiError)) {
      enterPanel()
      return
    }
    if (isUnknownOutcome(error)) {
      enterPanel()
      // 服务端自己答出的 503 verify 一定带 recordId（路径里的产品编号），自动核对一次；
      // 网络错误与无体的 5xx 拿不到结论依据，停在面板由用户点「再查一次」。401 与 exit 已交给全局处理。
      if (error.payload.action === 'verify' && error.status !== 401) await verify()
      return
    }
    if (error.status === 409) {
      // 赠送停用被启用中的赠卡规则引用等冲突：保留原状态，红条显示后端原句。
      phase.value = 'idle'
      statusNotice.value = { variant: 'err', title: '变更被拒绝', text: error.payload.message }
      return
    }
    phase.value = 'idle'
    statusNotice.value = { variant: 'err', text: error.payload.message }
  }
}

/** 启停成功：写详情缓存、失效本账号的产品查询，提示条按动作取句式。 */
function succeeded(current: PendingToggle, view: GymCardProductView | LessonPackageProductView): void {
  queryClient.setQueryData(['products', owner, current.type, 'detail', view.id], view)
  void queryClient.invalidateQueries({ queryKey: ['products', owner] })
  phase.value = 'idle'
  statusNotice.value = toggleNotice(view, current.action, view.name)
}

/** 进入待核实面板：只按编号重读详情，不重发变更请求。 */
function enterPanel(): void {
  phase.value = 'pending'
  panel.value = true
  note.value = 'unchecked'
}

/**
 * 按编号重读详情核对（503 verify 后自动触发，或用户点「再查一次」）：开关与目标值一致按成功处理
 * （写缓存与成功提示，不声称是这次提交建立的——读数只说明当前状态）；不一致退出面板回到正常态，
 * 徽标显示读到的现状并给警示条说明上次变更没有确认生效，用户再点启停按钮是新的一次操作。
 * 核对失败停在面板，可稍后再查。
 */
async function verify(): Promise<void> {
  const current = pendingToggle
  if (!current || phase.value === 'verifying') return
  phase.value = 'verifying'
  try {
    const view = current.type === 'lesson-package'
      ? await api.getLessonPackageProduct(current.productId)
      : await api.getGymCardProduct(current.productId)
    // 读数返回时页面已换到另一条产品：不再跟进（原产品的详情缓存在换产品时已经失效）。
    if (!owns(current)) return
    const valid = current.type === 'gym-card' ? isGymCardProductView(view) : isLessonPackageProductView(view)
    if (!valid) {
      verifyFailed()
      return
    }
    const actual = current.action === 'sale' ? view.isSaleEnabled : (view as DurationGymCardProductView).isGiftEnabled
    if (actual !== current.enabled) {
      // 状态与目标不一致：不写缓存，退出面板显示现状，用警示条说明上一次变更没有确认生效，由用户决定是否再操作。
      phase.value = 'idle'
      panel.value = false
      statusNotice.value = {
        variant: 'warn',
        title: current.action === 'sale' ? '销售状态待确认' : '赠送状态待确认',
        text: '上次变更没有确认生效：查到的当前状态与要变更的目标不一致，已显示当前状态，可以重新操作。',
      }
      return
    }
    succeeded(current, view)
    panel.value = false
  } catch {
    // 核对失败时页面已换到另一条产品：同样不写界面。
    if (owns(current)) verifyFailed()
  }
}

function verifyFailed(): void {
  phase.value = 'pending'
  note.value = 'failed'
}

/** 页面仍拥有这次启停：没有换到另一条产品（换产品会清掉 pendingToggle）。 */
function owns(current: PendingToggle): boolean {
  return pendingToggle === current
}

/** 上一条产品的启停还没有结论：变更可能已经生效，让它那条详情缓存失效。 */
function expireToggle(current: PendingToggle): void {
  void queryClient.invalidateQueries({ queryKey: ['products', owner, current.type, 'detail', current.productId] })
}

/** 换产品时上一条产品的启停还没有结论（请求在途，或停在待核实时）：先让它的详情缓存失效。 */
function expireIfUnresolved(): void {
  const current = pendingToggle
  if (current && (busy.value || panel.value)) expireToggle(current)
}

/**
 * 路由换到另一条产品的详情页（同一条路由记录，页面实例被复用，入口是浏览器历史的跳转菜单）：丢掉上一条产品的
 * 待核见面板与提示条，在途的启停因 pendingToggle 已清空而不再跟进界面。上一条产品的启停还没有结论时先让它那条
 * 详情缓存失效（变更可能已经生效）。类别与编号一起看：健身卡与课包是两条路由记录，同一个页面组件在两边复用。
 * 用同步 watch：编号一变就重置，一定先于查询键切换后的界面更新。
 */
watch([productType, productId], () => {
  expireIfUnresolved()
  pendingToggle = null
  phase.value = 'idle'
  note.value = 'unchecked'
  panel.value = false
  statusNotice.value = null
}, { flush: 'sync' })
</script>
