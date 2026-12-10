<template>
  <section class="sheet sale-result" aria-label="销售结果">
    <NoticeBar variant="ok" title="已办理">
      {{ outcome.order.kind === 'gym_card' ? '健身房卡已售出。' : '私教课包已售出。' }}
    </NoticeBar>

    <div class="sale-result__grid">
      <div>
        <h2 class="section-title">订单</h2>
        <dl class="kv">
          <dt>订单编号</dt>
          <dd class="num">{{ outcome.order.id }}</dd>
          <dt>种类</dt>
          <dd>{{ KIND_LABELS[outcome.order.kind] }}</dd>
          <dt>金额</dt>
          <dd class="num">{{ outcome.order.totalAmount }}</dd>
          <dt>售出时间</dt>
          <dd class="num">{{ formatDateTime(outcome.order.soldAt) }}</dd>
          <dt>操作者编号</dt>
          <dd class="num">{{ outcome.order.operatorId }}</dd>
        </dl>
      </div>
      <div>
        <h2 class="section-title">付款</h2>
        <dl class="kv">
          <dt>金额</dt>
          <dd class="num">{{ outcome.payment.amount }}</dd>
          <dt>方式</dt>
          <dd>{{ METHOD_LABELS[outcome.payment.method] }}</dd>
          <dt>时间</dt>
          <dd class="num">{{ formatDateTime(outcome.payment.paidAt) }}</dd>
          <dt>操作者编号</dt>
          <dd class="num">{{ outcome.payment.operatorId }}</dd>
        </dl>
      </div>
    </div>

    <h2 class="section-title">产生的权益</h2>
    <!-- 售卡：期限卡原样显示服务端算出的实际生效期与生效策略；次卡显示总次数。 -->
    <template v-if="'card' in outcome">
      <dl v-if="outcome.card.kind === 'duration'" class="kv">
        <dt>健身卡</dt>
        <dd>{{ outcome.card.name }}</dd>
        <dt>生效期</dt>
        <dd class="num">{{ outcome.card.validFrom }} 至 {{ outcome.card.validUntil }}</dd>
        <dt>生效策略</dt>
        <dd>{{ POLICY_LABELS[outcome.card.startPolicy] }}</dd>
      </dl>
      <dl v-else class="kv">
        <dt>健身卡</dt>
        <dd>{{ outcome.card.name }}</dd>
        <dt>次数</dt>
        <dd class="num">共 {{ outcome.card.totalEntries }} 次</dd>
      </dl>
    </template>

    <!-- 售课包：课包条款与逐张赠卡；赠卡与发放记录按 gymCardId 对应，生效期都是服务端算出的值。 -->
    <template v-else>
      <dl class="kv">
        <dt>课包</dt>
        <dd>{{ outcome.package.name }}</dd>
        <dt>总课节</dt>
        <dd class="num">{{ outcome.package.totalLessons }}</dd>
        <dt>有效期</dt>
        <dd class="num">{{ outcome.package.validUntil ?? '长期' }}<template v-if="outcome.package.validUntil">（自 {{ outcome.package.validFrom }} 起）</template></dd>
      </dl>
      <template v-if="outcome.giftGrants.length > 0">
        <h2 class="section-title">本单赠卡</h2>
        <ul class="gift-list">
          <li v-for="grant in outcome.giftGrants" :key="grant.id">
            <span class="gift-list__seq num">{{ grant.sequence }}</span>
            <span class="gift-list__card">{{ giftCardOf(grant.gymCardId)?.name ?? '—' }}</span>
            <span v-if="giftCardTerm(grant.gymCardId)" class="gift-list__term num">
              {{ giftCardTerm(grant.gymCardId) }}
            </span>
          </li>
        </ul>
      </template>
    </template>

    <div class="form__actions">
      <RouterLink class="btn btn-primary" :to="`/front/orders/${outcome.order.id}`">查看订单详情</RouterLink>
      <button type="button" class="btn btn-secondary" @click="emit('again')">再办一笔</button>
    </div>
  </section>
</template>
<script setup lang="ts">
import { RouterLink } from 'vue-router'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { formatDateTime } from '../../../shared/format'
import { KIND_LABELS, METHOD_LABELS, POLICY_LABELS } from '../types'
import type { GymCardSaleResult, LessonPackageSaleResult } from '../types'

/**
 * 销售办理页的结果面板：提交成功或核实成功后展示订单、付款与产生的权益。
 * 金额、生效期与赠卡次序都原样显示服务端算出的值，页面不自行推算。
 */
const props = defineProps<{ outcome: GymCardSaleResult | LessonPackageSaleResult }>()

const emit = defineEmits<{ again: [] }>()

/** 赠送记录对应的赠卡：在 giftedCards 里按编号找；对应不上时名称留占位。 */
function giftCardOf(gymCardId: string): LessonPackageSaleResult['giftedCards'][number] | undefined {
  return 'giftedCards' in props.outcome ? props.outcome.giftedCards.find(card => card.id === gymCardId) : undefined
}

/** 赠卡的生效期文字：期限卡返回「起 至 止」，次卡没有生效期（返回 undefined 不渲染）。 */
function giftCardTerm(gymCardId: string): string | undefined {
  const card = giftCardOf(gymCardId)
  return card !== undefined && card.kind === 'duration' ? `${card.validFrom} 至 ${card.validUntil}` : undefined
}
</script>
