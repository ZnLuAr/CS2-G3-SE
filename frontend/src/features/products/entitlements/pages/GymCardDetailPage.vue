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
      <div class="sheet detail detail--entitlement">
        <dl class="kv">
          <dt>名称</dt><dd>{{ card.name }}</dd>
          <dt>种类</dt><dd>{{ card.kind === 'duration' ? '期限卡' : '次卡' }}</dd>
          <template v-if="card.kind === 'duration'">
            <dt>有效期</dt><dd class="num">{{ card.validFrom }} ～ {{ card.validUntil }}</dd>
          </template>
          <template v-else>
            <dt>剩余次数</dt><dd class="num">{{ card.remainingEntries }}/{{ card.totalEntries }} 次</dd>
          </template>
          <dt>来源</dt><dd>{{ card.origin.kind === 'purchase' ? '购买' : '赠送' }}</dd>
          <dt>状态</dt><dd><EntitlementStatusBadge :status="card.status" /></dd>
        </dl>
      </div>
    </template>
    <p class="footnote">时间按浏览器时区显示。</p>
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import { invalidEntitlementResponse, isGymCardView, useEntitlementApi } from '../api'
import type { GymCardView } from '../api'
import EntitlementStatusBadge from '../components/EntitlementStatusBadge.vue'

/**
 * 健身卡详情页：本提交先落核心字段（名称、种类、有效期或剩余次数、来源、状态），
 * 条款与来源明细、作废确认随后续提交补齐。路径编号非法时守卫判 false，按加载失败处理。
 */
const api = useEntitlementApi()
const route = useRoute()
const owner = computed(() => useAppContext().auth.actor?.accountId ?? 'anonymous')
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
</script>
