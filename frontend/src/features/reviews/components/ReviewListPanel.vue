<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留，记分牌也保留。
         翻页或改条件期间 data 还是上一查询的占位数据，总数不能和新的筛选摘要并排显示，先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="评价"
      unit="条"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <form v-if="variant === 'admin'" class="filters" aria-label="筛选评价" @submit.prevent="applyFilters">
      <div class="field-id">
        <input
          :value="memberId"
          class="input"
          type="text"
          inputmode="numeric"
          placeholder="会员编号"
          aria-label="会员编号"
          maxlength="19"
          :aria-invalid="memberIdInvalid || undefined"
          :aria-describedby="memberIdInvalid ? 'review-member-id-error' : undefined"
          @input="onIdInput($event, 'memberId')"
        />
        <p v-if="memberIdInvalid" id="review-member-id-error" class="field__error">编号应是不以 0 开头的正整数。</p>
      </div>
      <div class="field-id">
        <input
          :value="coachId"
          class="input"
          type="text"
          inputmode="numeric"
          placeholder="教练编号"
          aria-label="教练编号"
          maxlength="19"
          :aria-invalid="coachIdInvalid || undefined"
          :aria-describedby="coachIdInvalid ? 'review-coach-id-error' : undefined"
          @input="onIdInput($event, 'coachId')"
        />
        <p v-if="coachIdInvalid" id="review-coach-id-error" class="field__error">编号应是不以 0 开头的正整数。</p>
      </div>
      <span class="btns">
        <button v-if="filtered" type="button" class="btn btn-quiet" @click="clearFilters">清除筛选</button>
        <button type="submit" class="btn btn-secondary">搜索</button>
      </span>
    </form>
    <LoadingState v-if="isPending" :message="pendingMessage" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      :title="errorTitle(false)"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        :title="errorTitle(true)"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="emptyTitle"
        :message="emptyMessage"
      >
        <template v-if="filtered" #actions>
          <button type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧；放在 .sheet 外面，因为 .sheet 为了圆角裁切溢出 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <ReviewTable :rows="data.items" :show-member="variant !== 'member'" />
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="条评价"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p v-if="data" class="footnote">时间按浏览器时区显示。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId } from '../../../shared/api/types'
import type { ReviewListParams } from '../api'
import { useReviewApi } from '../api'
import { PAGE_SIZES, hasListFilters, parseListQuery, toListParams, toLocationQuery, type ReviewListQuery } from '../listQuery'
import ReviewTable from './ReviewTable.vue'

/**
 * 教练与管理员共用的评价列表面板：variant 决定表格列与全部文案（member 由会员页复用表格）。
 * 路径是路由的事，组件不读 route.path 做前缀判断——改路径前缀不会悄悄弄坏这里的分支。
 */
const props = defineProps<{ variant: 'member' | 'coach' | 'admin' }>()

const api = useReviewApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<ReviewListQuery>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed<ReviewListParams>(() => toListParams(list.value))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['reviews', owner, params],
  queryFn: ({ queryKey, signal }) => api.listReviews(queryKey[2] as ReviewListParams, signal),
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件；会员与教练页范围由服务端定，显示「未筛选」。 */
const activeFilters = computed(() => {
  if (props.variant !== 'admin') return []
  const parts: string[] = []
  if (list.value.memberId) parts.push(`会员 ${list.value.memberId}`)
  if (list.value.coachId) parts.push(`教练 ${list.value.coachId}`)
  return parts
})

// 管理员筛选输入框的草稿；地址栏变化（前进后退、清除筛选）时同步回来。
const memberId = ref(list.value.memberId)
const coachId = ref(list.value.coachId)
const memberIdInvalid = computed(() => memberId.value !== '' && !isEntityId(memberId.value))
const coachIdInvalid = computed(() => coachId.value !== '' && !isEntityId(coachId.value))
watch(() => [list.value.memberId, list.value.coachId], ([nextMember, nextCoach]) => {
  memberId.value = nextMember
  coachId.value = nextCoach
})

function onIdInput(event: Event, target: 'memberId' | 'coachId'): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  if (target === 'memberId') memberId.value = next
  else coachId.value = next
}

/** 非法编号不发送请求：提示在输入框下，submit 只在两个编号都合法时生效。 */
function applyFilters(): void {
  if (memberIdInvalid.value || coachIdInvalid.value) return
  writeQuery({ memberId: memberId.value, coachId: coachId.value, page: 1 })
}

function clearFilters(): void {
  memberId.value = ''
  coachId.value = ''
  writeQuery({ memberId: '', coachId: '', page: 1 })
}

function writeQuery(next: Partial<ReviewListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}

const pendingMessage = computed(() => (props.variant === 'coach' ? '正在加载课次评价…' : props.variant === 'admin' ? '正在加载评价…' : '正在加载已提交的评价…'))

function errorTitle(refresh: boolean): string {
  if (props.variant === 'coach') return refresh ? '课次评价刷新失败' : '课次评价加载失败'
  if (props.variant === 'admin') return refresh ? '评价查询刷新失败' : '评价查询加载失败'
  return refresh ? '已提交的评价刷新失败' : '已提交的评价加载失败'
}

/** 空态三分：无筛选的空库、有筛选的无结果、越界页。会员页没有筛选，只有空库一种。 */
const emptyTitle = computed(() => {
  if (filtered.value) return '没有找到匹配的评价'
  if (list.value.page > 1) return '这一页没有评价记录'
  if (props.variant === 'coach') return '还没有收到课次评价'
  if (props.variant === 'admin') return '还没有评价记录'
  return '还没有提交过评价'
})

const emptyMessage = computed(() => {
  if (filtered.value) return '换个编号再查，或清除筛选查看全部。'
  if (list.value.page > 1) return '页码超出了范围，正在回到第 1 页。'
  if (props.variant === 'coach') return '会员完成并结课后可以评价这节课。'
  if (props.variant === 'admin') return '会员完成预约后可以提交评价。'
  return '完成并结课的预约可以在这里评价。'
})
</script>
