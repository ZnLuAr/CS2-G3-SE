<template>
  <div class="page">
    <RouterLink class="back" :to="backPath">{{ backLabel }}</RouterLink>
    <!-- 作废提示放在详情状态分支之外：结果未知后的重读也可能失败，替换式错误态不能把待核实的说明一起遮掉 -->
    <NoticeBar v-if="voidOutcomeNotice" :variant="voidOutcomeNotice.variant">
      <p>{{ voidOutcomeNotice.text }}</p>
      <template v-if="canReread" #actions>
        <button type="button" class="btn btn-quiet" @click="verifyByReread">重新核实</button>
      </template>
    </NoticeBar>
    <LoadingState v-if="isPending" message="正在加载健身卡详情…" />
    <ErrorState
      v-else-if="isError"
      title="健身卡详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="card">
      <section class="detail-block" aria-label="健身卡详情">
        <div class="sheet detail detail--entitlement">
          <dl class="kv">
            <dt>编号</dt><dd class="num">{{ card.id }}</dd>
            <dt>名称</dt><dd>{{ card.name }}</dd>
            <dt>种类</dt><dd>{{ card.kind === 'duration' ? '期限卡' : '次卡' }}</dd>
            <dt>持卡会员</dt>
            <dd><RouterLink class="num" :to="memberPath">{{ memberLabel }}</RouterLink></dd>
            <dt>产品编号</dt><dd class="num">{{ card.productId }}</dd>
            <template v-if="card.kind === 'duration'">
              <dt>有效期</dt><dd class="num">{{ card.validFrom }} ～ {{ card.validUntil }}</dd>
              <dt>有效天数</dt><dd class="num">{{ card.validDays }} 天</dd>
              <dt>生效方式</dt><dd>{{ card.startPolicy === 'immediate' ? '立即生效' : '顺延生效' }}</dd>
            </template>
            <template v-else>
              <dt>入场次数</dt><dd class="num">{{ card.remainingEntries }}/{{ card.totalEntries }} 次</dd>
            </template>
            <dt>状态</dt><dd><EntitlementStatusBadge :status="card.status" /></dd>
            <template v-if="card.origin.kind === 'purchase'">
              <dt>来源</dt><dd>购买</dd>
              <dt>销售订单</dt><dd class="num">{{ card.origin.saleOrderId }}（明细 {{ card.origin.saleItemId }}）</dd>
            </template>
            <template v-else>
              <dt>来源</dt><dd>赠送</dd>
              <dt>赠卡编号</dt><dd class="num">{{ card.origin.giftGrantId }}</dd>
              <dt>触发订单</dt><dd class="num">{{ card.origin.triggerSaleOrderId }}（明细 {{ card.origin.triggerSaleItemId }}）</dd>
              <dt>赠卡规则版本</dt><dd class="num">{{ card.origin.giftRuleId }}</dd>
            </template>
            <dt>创建时间</dt><dd class="num">{{ formatDateTime(card.createdAt) || '—' }}</dd>
            <dt>更新时间</dt><dd class="num">{{ formatDateTime(card.updatedAt) || '—' }}</dd>
          </dl>
          <!-- 作废只对管理员开放（Service 判定权限）；已作废的卡没有必要再作废，按钮禁用并说明原因；请求在途时同样禁用，避免重复提交 -->
          <template v-if="isAdmin">
            <button type="button" class="btn btn-danger" :disabled="card.status !== 'active' || voiding || voidInFlight" @click="voiding = true">
              {{ voidInFlight ? '正在作废…' : '作废这张卡' }}
            </button>
            <p v-if="card.status !== 'active'" class="footnote">这张卡已作废，不能再作废。</p>
          </template>
        </div>
        <p class="footnote">时间按浏览器时区显示。</p>
      </section>
      <ConfirmDialog
        v-model:open="voiding"
        title="作废健身卡"
        :message="voidMessage"
        confirm-label="确认作废"
        danger
        @confirm="submitVoid"
      />
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import { isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import { formatDateTime } from '../../../../shared/format'
import { memberDetailPath } from '../../../members/listQuery'
import { gymCardListPath } from '../listQuery'
import { invalidEntitlementResponse, isGymCardView, useEntitlementApi } from '../api'
import type { GymCardView } from '../api'
import EntitlementStatusBadge from '../components/EntitlementStatusBadge.vue'

/**
 * 健身卡详情页：按期限卡 / 次卡两个卡形显示条款、来源明细与状态；管理员可作废生效中的卡。
 * 作废走既有确认对话框（确认即提交）；409 显示拒绝原因，结果未知时按卡编号重读详情比对状态。
 */
const api = useEntitlementApi()
const route = useRoute()
const queryClient = useQueryClient()
const actor = useAppContext().auth.actor
const owner = computed(() => actor?.accountId ?? 'anonymous')
const isAdmin = actor?.role === 'admin'
const cardId = computed(() => String(route.params.cardId ?? ''))

const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['gym-card', owner, cardId],
  queryFn: async ({ signal }): Promise<GymCardView> => {
    const view = await api.getGymCard(cardId.value, signal)
    if (!isGymCardView(view)) throw invalidEntitlementResponse()
    return view
  },
})
const card = computed(() => data.value)

/** 持卡会员的入口：员工视角链接会员详情，会员视角就是自己的资料页。 */
const memberPath = computed(() => (actor?.role === 'member' ? '/profile' : memberDetailPath(card.value?.memberId ?? '')))
const memberLabel = computed(() => `会员 ${card.value?.memberId ?? ''}`)

/** 返回入口：会员视角回自己的健身卡列表，员工视角带定位的会员编号回同一会员的列表。 */
const backPath = computed(() => (actor?.role === 'member' ? gymCardListPath() : gymCardListPath(card.value?.memberId ?? '')))
const backLabel = actor?.role === 'member' ? '返回我的健身卡' : '返回健身卡'

const voiding = ref(false)
/** 作废请求在途：确认后到响应回来之前按钮禁用，防止同一条破坏性请求被重复发出。 */
const voidInFlight = ref(false)
/** 有一次作废的结果未知：提示随当前详情状态计算，直到读到「已作废」或换页。 */
const voidUncertain = ref(false)
const voidNotice = ref<{ variant: 'ok' | 'warn' | 'err'; text: string } | null>(null)

/** 页面上显示的作废提示：固定的结论（成功或失败原因）优先；结果未知期间按当前详情状态计算，详情读不到时保留待核实说明。 */
const voidOutcomeNotice = computed<{ variant: 'ok' | 'warn' | 'err'; text: string } | null>(() => {
  if (voidNotice.value) return voidNotice.value
  if (!voidUncertain.value) return null
  if (card.value?.status === 'void') return { variant: 'ok', text: '已作废。' }
  if (isError.value) return { variant: 'warn', text: '作废结果未知：暂时读不到这张卡的状态，请重试或稍后重新打开本页核实。' }
  return { variant: 'warn', text: '作废结果未知：这张卡仍是生效中。重新核实只查询状态，不会再提交作废。' }
})

/** 提示旁放「重新核实」按钮的时机：结果未知、详情读得到、卡仍生效中；已作废（核实完成）、读不到状态（错误态自带重试）与被拒时都不放。 */
const canReread = computed(() =>
  voidUncertain.value && !voidNotice.value && !isError.value && card.value !== undefined && card.value.status !== 'void')

/** 后端 409 的拒绝原因句末不一定带句号，提示条里补齐再显示。 */
function withPeriod(text: string): string {
  return /[。．.!！?？]$/.test(text) ? text : `${text}。`
}

/** 确认对话框的正文：写明会员、卡名、编号、有效期或剩余次数与影响。 */
const voidMessage = computed(() => {
  if (!card.value) return ''
  const view = card.value
  const validity = view.kind === 'duration' ? `${view.validFrom}～${view.validUntil}` : `剩余 ${view.remainingEntries} 次`
  return `将作废会员 ${view.memberId} 的「${view.name}」（编号 ${view.id}，${view.kind === 'duration' ? '期限卡' : '次卡'}，${validity}）。`
    + '作废后这张卡不能再作为入场来源，未用次数或剩余天数一并作废，历史记录保留。'
})

/** 确认作废：在途时不重复发起；成功后失效详情、列表与资格缓存并提示；409 显示 Service 原句；结果未知按编号重读详情核实。 */
async function submitVoid(): Promise<void> {
  const target = card.value
  if (!target || voidInFlight.value) return
  voidInFlight.value = true
  voidNotice.value = null
  voidUncertain.value = false
  try {
    const view = await api.voidGymCard(target.id)
    if (isGymCardView(view)) {
      queryClient.setQueryData(['gym-card', owner.value, cardId.value], view)
      void queryClient.invalidateQueries({ queryKey: ['gym-cards', owner.value] })
      void queryClient.invalidateQueries({ queryKey: ['gym-membership', owner.value] })
      voidNotice.value = { variant: 'ok', text: '已作废。' }
    } else {
      await verifyByReread()
    }
  } catch (submitError) {
    if (isUnknownOutcome(submitError)) await verifyByReread()
    else voidNotice.value = { variant: 'err', text: withPeriod(`作废没有完成：${loadFailureMessage(submitError)}`) }
  } finally {
    voidInFlight.value = false
  }
}

/** 结果未知只读核实：记下待核实标志后重读详情，不重发作废请求；之后提示随当前详情状态计算。 */
async function verifyByReread(): Promise<void> {
  voidNotice.value = null
  voidUncertain.value = true
  await refetch()
}
</script>
