<template>
  <div class="page">
    <RouterLink class="back" :to="backPath">{{ backLabel }}</RouterLink>
    <!-- 作废提示放在详情状态分支之外：结果未知后的重读也可能失败，替换式错误态不能把待核实的说明一起遮掉 -->
    <NoticeBar v-if="voidOutcomeNotice" :variant="voidOutcomeNotice.variant"><p>{{ voidOutcomeNotice.text }}</p></NoticeBar>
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
            <dd class="num">{{ pkg.availableLessons }} 可用、{{ pkg.reservedLessons }} 占用、{{ pkg.totalLessons - pkg.remainingLessons }} 已消耗</dd>
            <dt>有效期</dt>
            <dd class="num">
              <template v-if="pkg.validUntil">{{ pkg.validFrom }} ～ {{ pkg.validUntil }}</template>
              <template v-else>{{ pkg.validFrom }} 起，无截止日期</template>
            </dd>
            <dt>状态</dt><dd><EntitlementStatusBadge :status="pkg.status" /></dd>
            <dt>创建时间</dt><dd class="num">{{ formatDateTime(pkg.createdAt) || '—' }}</dd>
            <dt>更新时间</dt><dd class="num">{{ formatDateTime(pkg.updatedAt) || '—' }}</dd>
          </dl>
          <!-- 作废只对管理员开放（Service 判定权限）；已作废的课包没有必要再作废，按钮禁用并说明原因；请求在途时同样禁用，避免重复提交 -->
          <template v-if="isAdmin">
            <button type="button" class="btn btn-danger" :disabled="pkg.status !== 'active' || voiding || voidInFlight" @click="voiding = true">
              {{ voidInFlight ? '正在作废…' : '作废这个课包' }}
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
import { packageListPath } from '../listQuery'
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

/** 返回入口：会员视角回自己的课包列表，员工视角带定位的会员编号回同一会员的列表。 */
const backPath = computed(() => (actor?.role === 'member' ? packageListPath() : packageListPath(pkg.value?.memberId ?? '')))
const backLabel = actor?.role === 'member' ? '返回我的课包' : '返回课包'

/** 后端 409 的拒绝原因句末不一定带句号，提示条里补齐再显示。 */
function withPeriod(text: string): string {
  return /[。．.!！?？]$/.test(text) ? text : `${text}。`
}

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
  if (pkg.value?.status === 'void') return { variant: 'ok', text: '已作废。' }
  if (isError.value) return { variant: 'warn', text: '作废结果未知：暂时读不到这个课包的状态，请重试或稍后重新打开本页核实。' }
  return { variant: 'warn', text: '作废结果未知：这个课包仍是生效中，请稍后重新打开本页核实。' }
})

/** 确认对话框的正文：写明会员、课包名、编号、课节余额与影响。 */
const voidMessage = computed(() => {
  if (!pkg.value) return ''
  const view = pkg.value
  return `将作废会员 ${view.memberId} 的「${view.name}」（编号 ${view.id}，剩余 ${view.availableLessons} 节可用课节）。`
    + '作废后这个课包不能再约课，历史记录保留。'
})

/** 确认作废：在途时不重复发起；成功后失效详情与列表缓存并提示；409 显示 Service 原句；结果未知按编号重读详情核实。 */
async function submitVoid(): Promise<void> {
  const target = pkg.value
  if (!target || voidInFlight.value) return
  voidInFlight.value = true
  voidNotice.value = null
  voidUncertain.value = false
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
