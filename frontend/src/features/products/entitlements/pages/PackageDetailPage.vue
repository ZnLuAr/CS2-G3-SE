<template>
  <div class="page">
    <LoadingState v-if="isPending" message="正在加载课包详情…" />
    <ErrorState
      v-else-if="isError"
      title="课包详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="pkg">
      <div class="sheet detail detail--entitlement">
        <dl class="kv">
          <dt>名称</dt><dd>{{ pkg.name }}</dd>
          <dt>总课节</dt><dd class="num">{{ pkg.totalLessons }}</dd>
          <dt>余额</dt><dd class="num">{{ pkg.availableLessons }} 可用 · {{ pkg.reservedLessons }} 占用 · {{ pkg.totalLessons - pkg.remainingLessons }} 已消耗</dd>
          <dt>有效期</dt>
          <dd class="num">
            <template v-if="pkg.validUntil">{{ pkg.validFrom }} ～ {{ pkg.validUntil }}</template>
            <template v-else>{{ pkg.validFrom }} 起，无截止日期</template>
          </dd>
          <dt>状态</dt><dd><EntitlementStatusBadge :status="pkg.status" /></dd>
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
import { invalidEntitlementResponse, isLessonPackageView, useEntitlementApi } from '../api'
import type { LessonPackageView } from '../api'
import EntitlementStatusBadge from '../components/EntitlementStatusBadge.vue'

/**
 * 课包详情页：本提交先落核心字段（名称、课节余额三分类、有效期、状态），
 * 来源明细与作废确认随后续提交补齐。路径编号非法时守卫判 false，按加载失败处理。
 */
const api = useEntitlementApi()
const route = useRoute()
const owner = computed(() => useAppContext().auth.actor?.accountId ?? 'anonymous')
const packageId = computed(() => String(route.params.packageId ?? ''))

const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['lesson-package', owner, packageId],
  queryFn: async ({ signal }): Promise<LessonPackageView> => {
    const view = await api.getPackage(packageId.value, signal)
    if (!isLessonPackageView(view)) throw invalidEntitlementResponse()
    return view
  },
})
const pkg = computed(() => data.value)
</script>
