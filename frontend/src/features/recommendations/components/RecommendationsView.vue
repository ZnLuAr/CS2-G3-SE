<template>
  <section class="rec" aria-label="课程推荐结果">
    <div v-if="showSummary" class="rec-summary">
      <span class="rec-summary__control">
        <span class="rec-summary__label">显示</span>
        <span class="seg" role="group" aria-label="显示数量">
          <button v-for="option in TOP_N_OPTIONS" :key="option" type="button" :aria-pressed="topN === option" @click="changeTopN(option)">
            <span class="num">{{ option }}</span>
          </button>
        </span>
      </span>
      <!-- 摘要行只复述查询结果里真实存在的数字：总条数可能大于显示条数（topN 截断），两者分开写 -->
      <p v-if="settled && data" class="rec-summary__total">
        共 <span class="num">{{ data.total }}</span> 门可推荐课程<template v-if="data.total > data.items.length">，按推荐顺序显示前 <span class="num">{{ data.items.length }}</span> 门</template>
      </p>
    </div>
    <LoadingState v-if="isPending" message="正在加载课程推荐…" />
    <!-- 404 单独成态：同键重试必然再 404，前台页的出路是换会员，会员页的说明是联系前台 -->
    <ErrorState v-else-if="notFound && variant === 'front'" title="没有找到这名会员" message="会员编号对应的档案不存在，或当前账号无法查看。">
      <template #actions>
        <button type="button" class="btn btn-secondary" @click="emit('reselect')">重新选择会员</button>
      </template>
    </ErrorState>
    <ErrorState v-else-if="notFound" title="没有找到本人会员档案" message="当前账号关联的会员档案不存在或不可见，请联系前台处理。" />
    <ErrorState
      v-else-if="isError && !settled"
      title="课程推荐加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留卡片，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="课程推荐刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空结论只对当前查询的完整结果下；改显示数量期间 data 还是上一查询的占位 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="variant === 'member' ? '现在没有可推荐的课程' : '这名会员现在没有可推荐的课程'"
        :message="variant === 'member'
          ? '推荐由系统根据上课记录定期刷新，刚启动或暂无可约课时会显示为空，稍后再来看看。'
          : '推荐由系统根据上课记录定期刷新，刚启动或暂无可约课时会显示为空。'"
      >
        <template v-if="variant === 'member'" #actions>
          <RouterLink class="btn btn-secondary" to="/sessions">去看课程安排</RouterLink>
        </template>
      </EmptyState>
      <template v-else>
        <div class="rec-list">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <RecommendationCard v-for="item in data.items" :key="item.courseId" :course="item" />
        </div>
        <p class="footnote">时间按浏览器时区显示；推荐分数只用于排序（0～1），不代表百分比；推荐结果由系统定期刷新。</p>
      </template>
    </template>
  </section>
</template>
<script setup lang="ts">
import { computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import type { EntityId, Page } from '../../../shared/api/types'
import { invalidRecommendationResponse, isRecommendedCoursePage, useRecommendationApi, type RecommendedCourseView } from '../api'
import { parseMemberId, toLocationQuery, TOP_N_OPTIONS } from '../listQuery'
import RecommendationCard from './RecommendationCard.vue'

/**
 * 推荐结果区：会员课程推荐页与前台课程推荐页共用。查询、显示数量分段、摘要行、
 * 推荐卡列表与全部结果状态都在这里；「查谁」由页面决定（本人编号或地址栏里的会员编号）。
 */
const props = defineProps<{ memberId: EntityId; topN: number; variant: 'member' | 'front' }>()
const emit = defineEmits<{ reselect: []; memberMissing: [missing: boolean] }>()

const api = useRecommendationApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 查询参数随 props 变化：改显示数量时组件不卸载，键变化自动重取（前台页换会员必先回面板，组件卸载重挂）。 */
const params = computed(() => ({ memberId: props.memberId, topN: props.topN }))

// useQuery 返回一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
// 2xx 响应体先过形状校验：不过就按读取失败处理，不渲染残缺内容。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['recommendations', owner, params],
  queryFn: async ({ queryKey, signal }): Promise<Page<RecommendedCourseView>> => {
    const requested = queryKey[2] as { memberId: EntityId; topN: number }
    const page = await api.listRecommendations(requested, signal)
    if (!isRecommendedCoursePage(page)) throw invalidRecommendationResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；改显示数量期间 data 是上一查询的占位数据，不能拿它下结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/** 推荐卡列表正在显示：摘要行与脚注跟着它出现，空结果与加载错误态不配分段与脚注。 */
const showSummary = computed(() => data.value !== undefined && !(settled.value && data.value.items.length === 0))

/** 后端对「会员不存在」与「越权查询」统一返回 404（不泄露会员是否存在）。 */
const notFound = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 404)

// 结论只在当前查询已拿到自己的结果时下（notFound 要求 isError，占位数据期间不成立），换会员时不会沿用上一会员的 404。
watch(notFound, value => emit('memberMissing', value), { immediate: true })

/** 分段点选把显示数量写进地址栏；保留地址栏里已有的会员编号（前台页），默认值 3 不带参数。 */
function changeTopN(next: number): void {
  void router.replace({ query: toLocationQuery({ memberId: parseMemberId(route.query.memberId), topN: next }) })
}
</script>
