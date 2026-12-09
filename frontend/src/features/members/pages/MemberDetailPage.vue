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
            <RouterLink v-if="isFront" class="btn btn-primary" :to="editPath">修改资料</RouterLink>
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
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, useId } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import StatusBadge from '../../../shared/components/StatusBadge.vue'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { frontRoles, roleHome } from '../../../shared/navigation'
import { isGymMembershipView, useEntitlementApi } from '../../products/entitlements/api'
import { isMemberView, malformedMemberView, useMemberApi } from '../api'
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
    return isGymMembershipView(view) ? view : null
  },
  enabled: computed(() => canSeeEntitlements && memberId.value !== undefined),
})

const relatedTitle = useId()
</script>
