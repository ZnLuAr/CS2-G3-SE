<template>
  <div class="page">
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
      <NoticeBar v-if="voidNotice" :variant="voidNotice.variant"><p>{{ voidNotice.text }}</p></NoticeBar>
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
          <!-- 作废只对管理员开放（Service 判定权限）；已作废的卡没有必要再作废，按钮禁用并说明原因 -->
          <template v-if="isAdmin">
            <button type="button" class="btn btn-danger" :disabled="card.status !== 'active' || voiding" @click="voiding = true">
              作废这张卡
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

const voiding = ref(false)
const voidNotice = ref<{ variant: 'ok' | 'warn' | 'err'; text: string } | null>(null)

/** 确认对话框的正文：写明会员、卡名、编号、有效期或剩余次数与影响。 */
const voidMessage = computed(() => {
  if (!card.value) return ''
  const view = card.value
  const validity = view.kind === 'duration' ? `${view.validFrom}～${view.validUntil}` : `剩余 ${view.remainingEntries} 次`
  return `将作废会员 ${view.memberId} 的「${view.name}」（编号 ${view.id}，${view.kind === 'duration' ? '期限卡' : '次卡'}，${validity}）。`
    + '作废后这张卡不能再作为入场来源，未用次数或剩余天数一并作废，历史记录保留。'
})

/** 确认作废：成功后失效详情、列表与资格缓存并提示；409 显示 Service 原句；结果未知按编号重读详情核实。 */
async function submitVoid(): Promise<void> {
  const target = card.value
  if (!target) return
  voidNotice.value = null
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
    else voidNotice.value = { variant: 'err', text: `作废没有完成：${loadFailureMessage(submitError)}` }
  }
}

/** 结果未知只读核实：重读详情，`status` 已是 void 就当成功；仍是 active 则提示待核实，不重发。 */
async function verifyByReread(): Promise<void> {
  await refetch()
  if (card.value?.status === 'void') voidNotice.value = { variant: 'ok', text: '已作废。' }
  else voidNotice.value = { variant: 'warn', text: '作废结果未知：这张卡仍是生效中，请稍后重新打开本页核实。' }
}
</script>
