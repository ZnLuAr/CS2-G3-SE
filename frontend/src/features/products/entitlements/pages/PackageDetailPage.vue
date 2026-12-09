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
      <NoticeBar v-if="voidNotice" :variant="voidNotice.variant"><p>{{ voidNotice.text }}</p></NoticeBar>
      <section class="detail-block" aria-label="课包详情">
        <div class="sheet detail detail--entitlement">
          <dl class="kv">
            <dt>编号</dt><dd class="num">{{ pkg.id }}</dd>
            <dt>名称</dt><dd>{{ pkg.name }}</dd>
            <dt>持课会员</dt>
            <dd><RouterLink class="num" :to="memberPath">{{ memberLabel }}</RouterLink></dd>
            <dt>产品编号</dt><dd class="num">{{ pkg.productId }}</dd>
            <dt>销售订单</dt><dd class="num">{{ pkg.saleOrderId }}（明细 {{ pkg.saleItemId }}）</dd>
            <dt>总课节</dt><dd class="num">{{ pkg.totalLessons }} 节</dd>
            <!-- 三分类互斥：可用由服务端算好，已消耗是总数减剩余 -->
            <dt>课节余额</dt>
            <dd class="num">{{ pkg.availableLessons }} 可用 · {{ pkg.reservedLessons }} 占用 · {{ pkg.totalLessons - pkg.remainingLessons }} 已消耗</dd>
            <dt>有效期</dt>
            <dd class="num">
              <template v-if="pkg.validUntil">{{ pkg.validFrom }} ～ {{ pkg.validUntil }}</template>
              <template v-else>{{ pkg.validFrom }} 起，无截止日期</template>
            </dd>
            <dt>状态</dt><dd><EntitlementStatusBadge :status="pkg.status" /></dd>
            <dt>创建时间</dt><dd class="num">{{ formatDateTime(pkg.createdAt) || '—' }}</dd>
            <dt>更新时间</dt><dd class="num">{{ formatDateTime(pkg.updatedAt) || '—' }}</dd>
          </dl>
          <!-- 作废只对管理员开放（Service 判定权限）；已作废的课包没有必要再作废，按钮禁用并说明原因 -->
          <template v-if="isAdmin">
            <button type="button" class="btn btn-danger" :disabled="pkg.status !== 'active' || voiding" @click="voiding = true">
              作废这个课包
            </button>
            <p v-if="pkg.status !== 'active'" class="footnote">这个课包已作废，不能再作废。</p>
          </template>
        </div>
        <p class="footnote">时间按浏览器时区显示。</p>
      </section>
      <ConfirmDialog
        v-model:open="voiding"
        title="作废课包"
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
import { invalidEntitlementResponse, isLessonPackageView, useEntitlementApi } from '../api'
import type { LessonPackageView } from '../api'
import EntitlementStatusBadge from '../components/EntitlementStatusBadge.vue'

/**
 * 课包详情页：课节余额三分类、有效期（可为无截止日期）与来源订单；管理员可作废生效中的课包。
 * 作废走既有确认对话框；课包尚有预约占用的课节时后端 409，页面显示拒绝原因。
 */
const api = useEntitlementApi()
const route = useRoute()
const queryClient = useQueryClient()
const actor = useAppContext().auth.actor
const owner = computed(() => actor?.accountId ?? 'anonymous')
const isAdmin = actor?.role === 'admin'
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

/** 持课会员的入口：员工视角链接会员详情，会员视角就是自己的资料页。 */
const memberPath = computed(() => (actor?.role === 'member' ? '/profile' : memberDetailPath(pkg.value?.memberId ?? '')))
const memberLabel = computed(() => `会员 ${pkg.value?.memberId ?? ''}`)

const voiding = ref(false)
const voidNotice = ref<{ variant: 'ok' | 'warn' | 'err'; text: string } | null>(null)

/** 确认对话框的正文：写明会员、课包名、编号、课节余额与影响。 */
const voidMessage = computed(() => {
  if (!pkg.value) return ''
  const view = pkg.value
  return `将作废会员 ${view.memberId} 的「${view.name}」（编号 ${view.id}，剩余 ${view.availableLessons} 节可用课节）。`
    + '作废后这个课包不能再约课，历史记录保留。'
})

/** 确认作废：成功后失效详情与列表缓存并提示；409 显示 Service 原句；结果未知按编号重读详情核实。 */
async function submitVoid(): Promise<void> {
  const target = pkg.value
  if (!target) return
  voidNotice.value = null
  try {
    const view = await api.voidPackage(target.id)
    if (isLessonPackageView(view)) {
      queryClient.setQueryData(['lesson-package', owner.value, packageId.value], view)
      void queryClient.invalidateQueries({ queryKey: ['lesson-packages', owner.value] })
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
  if (pkg.value?.status === 'void') voidNotice.value = { variant: 'ok', text: '已作废。' }
  else voidNotice.value = { variant: 'warn', text: '作废结果未知：这个课包仍是生效中，请稍后重新打开本页核实。' }
}
</script>
