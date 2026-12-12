<template>
  <div class="page">
    <!-- 「订单不存在」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="exit">{{ exitLabel }}</RouterLink>

    <ErrorState v-if="notFound" title="订单不存在" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="exit">{{ exitLabel }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载订单详情…" />
    <!-- 首次加载就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="订单详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有结果后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="订单详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />

      <section class="detail-block" aria-label="订单信息">
        <div class="sheet detail">
          <dl class="kv">
            <dt>订单编号</dt>
            <dd class="num">{{ data.order.id }}</dd>
            <dt>会员编号</dt>
            <dd class="num">{{ data.order.memberId }}</dd>
            <dt>种类</dt>
            <dd>{{ KIND_LABELS[data.order.kind] }}</dd>
            <dt>金额</dt>
            <dd class="num">{{ data.order.totalAmount }}</dd>
            <dt>售出时间</dt>
            <dd class="num">{{ formatDateTime(data.order.soldAt) }}</dd>
            <dt>操作者编号</dt>
            <dd class="num">{{ data.order.operatorId }}</dd>
          </dl>
          <!-- 前台与管理员可以顺着订单查会员档案；会员看本人的订单，不再提供同款入口 -->
          <RouterLink v-if="isFront" class="btn btn-secondary" :to="memberPath">查看会员档案</RouterLink>
        </div>
      </section>

      <section class="related-block" :aria-labelledby="itemsTitle">
        <h2 :id="itemsTitle" class="section-title">销售项目</h2>
        <div class="table-block">
          <div class="sheet">
            <table class="data order-items">
              <thead>
                <tr>
                  <th scope="col">产品</th>
                  <th scope="col">数量</th>
                  <th scope="col" class="c-price">单价</th>
                  <th scope="col" class="c-price">金额</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="item in data.items" :key="item.id">
                  <td class="c-product">{{ item.productName }}</td>
                  <td class="c-qty num" data-label="数量">{{ item.quantity }}</td>
                  <td class="c-price num" data-label="单价">{{ item.unitPrice }}</td>
                  <td class="c-price num" data-label="金额">{{ item.lineAmount }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section class="related-block" :aria-labelledby="paymentTitle">
        <h2 :id="paymentTitle" class="section-title">付款</h2>
        <div class="sheet detail">
          <dl class="kv">
            <dt>金额</dt>
            <dd class="num">{{ data.payment.amount }}</dd>
            <dt>方式</dt>
            <dd>{{ METHOD_LABELS[data.payment.method] }}</dd>
            <dt>时间</dt>
            <dd class="num">{{ formatDateTime(data.payment.paidAt) }}</dd>
            <dt>操作者编号</dt>
            <dd class="num">{{ data.payment.operatorId }}</dd>
          </dl>
        </div>
      </section>

      <section v-if="data.gymCards.length > 0" class="related-block" :aria-labelledby="cardsTitle">
        <h2 :id="cardsTitle" class="section-title">产生的健身房卡</h2>
        <div class="table-block">
          <div class="sheet">
            <table class="data order-cards">
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">种类</th>
                  <th scope="col">期限或次数</th>
                  <th scope="col">来源</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="card in data.gymCards" :key="card.id">
                  <td class="c-card">{{ card.name }}</td>
                  <td class="c-kind" data-label="种类">{{ card.kind === 'duration' ? '期限卡' : '次卡' }}</td>
                  <!-- 期限卡原样显示服务端算出的实际生效期与生效策略；次卡显示总次数与剩余次数 -->
                  <td v-if="card.kind === 'duration'" class="c-term num" data-label="期限">
                    {{ card.validFrom }} 至 {{ card.validUntil }}（{{ POLICY_LABELS[card.startPolicy] }}）
                  </td>
                  <td v-else class="c-term num" data-label="次数">共 {{ card.totalEntries }} 次，剩余 {{ card.remainingEntries }} 次</td>
                  <td class="c-origin" data-label="来源">{{ card.origin.originKind === 'purchase' ? '购买自本订单' : '赠送' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section v-if="data.lessonPackages.length > 0" class="related-block" :aria-labelledby="packagesTitle">
        <h2 :id="packagesTitle" class="section-title">产生的私教课包</h2>
        <div class="table-block">
          <div class="sheet">
            <table class="data order-packages">
              <thead>
                <tr>
                  <th scope="col">名称</th>
                  <th scope="col">总课节</th>
                  <th scope="col">剩余课节</th>
                  <th scope="col">有效期</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="package_ in data.lessonPackages" :key="package_.id">
                  <td class="c-card">{{ package_.name }}</td>
                  <td class="c-count num" data-label="总课节">{{ package_.totalLessons }}</td>
                  <td class="c-count num" data-label="剩余课节">{{ package_.remainingLessons }}</td>
                  <!-- 有效期不设时为长期；起止日期原样显示 -->
                  <td class="c-valid num" data-label="有效期">{{ package_.validUntil ?? '长期' }}（自 {{ package_.validFrom }} 起）</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section v-if="data.giftGrants.length > 0" class="related-block" :aria-labelledby="grantsTitle">
        <h2 :id="grantsTitle" class="section-title">赠送记录</h2>
        <div class="table-block">
          <div class="sheet">
            <table class="data order-grants">
              <thead>
                <tr>
                  <th scope="col">序号</th>
                  <th scope="col">赠卡编号</th>
                  <th scope="col">卡名称</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="grant in data.giftGrants" :key="grant.id">
                  <td class="c-seq num" data-label="序号">{{ grant.sequence }}</td>
                  <td class="c-grant-card num" data-label="赠卡编号">{{ grant.gymCardId }}</td>
                  <td class="c-card" data-label="卡名称">{{ cardNameOf(grant.gymCardId) }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <p class="footnote">时间按浏览器时区显示。</p>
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
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { frontRoles } from '../../../shared/navigation'
import { useSalesApi } from '../api'
import { saleOrderDetailKey } from '../query'

const KIND_LABELS: Record<'gym_card' | 'lesson_package', string> = { gym_card: '健身房卡', lesson_package: '私教课包' }
const METHOD_LABELS: Record<'cash' | 'card' | 'transfer', string> = { cash: '现金', card: '刷卡', transfer: '转账' }
const POLICY_LABELS: Record<'immediate' | 'append', string> = { immediate: '立即生效', append: '并入现有有效期' }

/**
 * 订单详情页：员工从订单查询进入，会员从我的订单进入，两个路由共用本页。
 * 串联销售项目、付款与本订单产生的卡、课包与赠送记录；权益只显示编号与摘要，
 * 不做跳转链接（权益页面交付后由其补）。404 统一显示「订单不存在」，不区分越权与不存在。
 */
const api = useSalesApi()
const route = useRoute()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号与角色只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'
const role = auth.actor?.role
const isFront = role !== undefined && frontRoles.includes(role)

/** 要查询的订单编号：从前台订单查询或会员我的订单两条路由的参数取。 */
const orderId = computed<EntityId | undefined>(() => {
  const param = route.params.orderId
  return isEntityId(param) ? param : undefined
})

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号，取消信号交给接口适配。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: saleOrderDetailKey(owner, orderId),
  queryFn: ({ queryKey, signal }) => api.getSaleOrder(queryKey[2] as EntityId, signal),
  // 编号不合法时根本不发请求，页面直接显示「订单不存在」。
  enabled: computed(() => orderId.value !== undefined),
})

/** 后端对「订单不存在」和「会员查他人订单」统一返回 404，编号不合法也归到同一种展示。 */
const notFound = computed(() => orderId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

const notFoundMessage = computed(() => {
  if (orderId.value !== undefined) return '这笔订单不存在，或当前账号无法查看。'
  return '订单编号应是不以 0 开头的正整数，请从订单列表重新进入。'
})

/** 返回入口：详情页不进侧栏，员工回到订单查询，会员回到我的订单。 */
const exit = isFront ? '/front/orders' : '/orders'
const exitLabel = isFront ? '返回订单查询' : '返回我的订单'

const memberPath = computed(() => (data.value ? `/front/members/${data.value.order.memberId}` : ''))

/** 赠送记录对应的卡名称：赠卡都在本订单的健身房卡里，按编号找；找不到时留空占位。 */
function cardNameOf(gymCardId: EntityId): string {
  const card = data.value?.gymCards.find(item => item.id === gymCardId)
  return card ? card.name : '—'
}

const itemsTitle = useId()
const paymentTitle = useId()
const cardsTitle = useId()
const packagesTitle = useId()
const grantsTitle = useId()
</script>
