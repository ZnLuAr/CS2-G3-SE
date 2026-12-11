<template>
  <div class="page">
    <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时表格与分页都保留。翻页或改条件期间先给骨架条 -->
    <Scoreboard
      v-if="!isError || settled"
      label="订单"
      unit="笔"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <!-- 筛选条：种类分段点击立即生效（带着当前草稿一起）；编号与日期在点「查询」提交时生效。
         输入校验不通过时「查询」禁用并在下方说明原因，输入全部留在筛选条里。 -->
    <form class="filters order-filters" aria-label="筛选订单" @submit.prevent="submit">
      <div v-if="mode === 'employee'" class="field-id">
        <input
          :value="draftMemberId"
          class="input"
          type="text"
          inputmode="numeric"
          placeholder="会员编号"
          aria-label="会员编号"
          maxlength="19"
          :aria-invalid="memberIdInvalid || undefined"
          :aria-describedby="formError ? 'order-filter-error' : undefined"
          @input="onIdInput('memberId', $event)"
        />
      </div>
      <div class="seg" role="group" aria-label="订单种类">
        <button
          v-for="option in KIND_OPTIONS"
          :key="option.value"
          type="button"
          :aria-pressed="list.kind === option.value"
          @click="select(option.value)"
        >{{ option.label }}</button>
      </div>
      <div v-if="mode === 'employee'" class="field-id">
        <input
          :value="draftOperatorId"
          class="input"
          type="text"
          inputmode="numeric"
          placeholder="操作者编号"
          aria-label="操作者编号"
          maxlength="19"
          :aria-invalid="operatorIdInvalid || undefined"
          :aria-describedby="formError ? 'order-filter-error' : undefined"
          @input="onIdInput('operatorId', $event)"
        />
      </div>
      <div class="field">
        <label class="field__label" for="order-filter-start">开始日期</label>
        <input
          id="order-filter-start"
          v-model="draftStart"
          class="input"
          type="date"
          :aria-invalid="dateError ? true : undefined"
          :aria-describedby="formError ? 'order-filter-error' : undefined"
        />
      </div>
      <div class="field">
        <label class="field__label" for="order-filter-end">结束日期</label>
        <input
          id="order-filter-end"
          v-model="draftEnd"
          class="input"
          type="date"
          :aria-invalid="dateError ? true : undefined"
          :aria-describedby="formError ? 'order-filter-error' : undefined"
        />
      </div>
      <span class="btns">
        <button v-if="filtered" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
        <button type="submit" class="btn btn-secondary" :disabled="formError !== null">查询</button>
      </span>
      <p v-if="formError" id="order-filter-error" class="field__error" role="alert">{{ formError }}</p>
    </form>
    <LoadingState v-if="isPending" message="正在加载订单列表…" />
    <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !settled"
      title="订单列表加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 当前查询已有结果，后台刷新失败：保留表格与分页，只在上方补错误与重试入口 -->
      <ErrorState
        v-if="isError"
        title="订单列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <!-- 空状态只对当前查询的完整结果下结论；翻页或改条件期间拿到的还是上一页的占位数据 -->
      <EmptyState v-if="settled && data.items.length === 0" :title="emptyTitle" :message="emptyMessage">
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clear">清除筛选</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <!-- 重新请求期间浮在筛选条与表格之间间隙的右侧 -->
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <table class="data order-table">
              <thead>
                <tr>
                  <th scope="col">订单编号</th>
                  <th scope="col">会员编号</th>
                  <th scope="col">种类</th>
                  <th scope="col" class="c-amount">金额</th>
                  <th scope="col">售出时间</th>
                  <th scope="col">操作者编号</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.items" :key="row.id">
                  <td class="c-id num">{{ row.id }}</td>
                  <td class="c-member num" data-label="会员编号">{{ row.memberId }}</td>
                  <td class="c-kind">{{ KIND_LABELS[row.kind] }}</td>
                  <td class="c-amount num" data-label="金额">{{ row.totalAmount }}</td>
                  <td class="c-sold num" data-label="售出时间">{{ formatDateTime(row.soldAt) }}</td>
                  <td class="c-operator num" data-label="操作者编号">{{ row.operatorId }}</td>
                  <td class="c-action">
                    <RouterLink class="btn btn-secondary" :to="orderDetailPath(row.id, mode)">详情</RouterLink>
                  </td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="笔订单"
          :page-size-options="PAGE_SIZES"
          @update:page="changePage"
          @update:page-size="changePageSize"
        />
      </template>
    </template>
    <p class="footnote">时间按浏览器时区显示；日期筛选按门店营业时区计算。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId } from '../../../shared/api/types'
import { formatDateTime } from '../../../shared/format'
import { useSalesApi } from '../api'
import {
  PAGE_SIZES, hasSaleOrderFilters, isCalendarDate, orderDetailPath,
  parseSaleOrderListQuery, saleOrderListKey, saleOrderListPlaceholder,
  toSaleOrderListParams, toSaleOrderLocationQuery, toSaleOrderRequestParams,
  type OrderKindView, type SaleOrderListMode, type SaleOrderListParams, type SaleOrderListQuery,
} from '../query'

/**
 * 订单列表页本体：员工订单查询与会员我的订单共用，模式由装配页传入。
 * 员工态多会员与操作者编号筛选；会员态没有这两项，服务端自动只查本人。
 * 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页；从详情返回列表时筛选与页码都在。
 */
const props = defineProps<{ mode: SaleOrderListMode }>()

const api = useSalesApi()
const route = useRoute()
const router = useRouter()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'

const KIND_OPTIONS: ReadonlyArray<{ value: OrderKindView; label: string }> = [
  { value: 'all', label: '全部' }, { value: 'gym_card', label: '健身房卡' }, { value: 'lesson_package', label: '私教课包' },
]
const KIND_LABELS: Record<'gym_card' | 'lesson_package', string> = { gym_card: '健身房卡', lesson_package: '私教课包' }

/** 筛选与分页从地址栏解析；无效值静默回落，不报错。 */
const list = computed(() => parseSaleOrderListQuery(route.query, props.mode))
const filtered = computed(() => hasSaleOrderFilters(list.value, props.mode))
// 查询键里的参数带入口模式（两种入口不共用缓存），发给接口的参数剥掉 mode。
const params = computed<SaleOrderListParams>(() => ({ ...toSaleOrderListParams(list.value, props.mode), mode: props.mode }))
// useQuery 返回的是一组 ref，解构后在模板里直接使用；取消信号交给接口适配，查询键变化时旧请求被中止。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: saleOrderListKey(owner, params),
  queryFn: ({ queryKey, signal }) => api.listSaleOrders(toSaleOrderRequestParams(queryKey[2] as SaleOrderListParams), signal),
  placeholderData: saleOrderListPlaceholder,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空」「越界」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/**
 * 地址栏里的页码超出范围（收藏的链接在数据变少后打开、手改地址栏）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：两条列表路由共用查询缓存，退回到某个越界页时挂载就可能直接命中缓存的空结果。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

// 地址栏变化（前进后退、清除筛选）时同步到输入框。
const draftMemberId = ref(list.value.memberId)
const draftOperatorId = ref(list.value.operatorId)
const draftStart = ref(list.value.start)
const draftEnd = ref(list.value.end)
watch(() => [list.value.memberId, list.value.operatorId, list.value.start, list.value.end], ([memberId, operatorId, start, end]) => {
  draftMemberId.value = memberId
  draftOperatorId.value = operatorId
  draftStart.value = start
  draftEnd.value = end
})

/** 只保留数字；值没变化时也把输入框里的非法字符去掉。 */
function onIdInput(field: 'memberId' | 'operatorId', event: Event): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '')
  if (input.value !== next) input.value = next
  if (field === 'memberId') draftMemberId.value = next
  else draftOperatorId.value = next
}

const memberIdInvalid = computed(() => draftMemberId.value !== '' && !isEntityId(draftMemberId.value))
const operatorIdInvalid = computed(() => draftOperatorId.value !== '' && !isEntityId(draftOperatorId.value))
const dateError = computed((): 'missing' | 'order' | 'maxDay' | null => {
  if (draftStart.value === '' && draftEnd.value === '') return null
  if (draftStart.value === '' || draftEnd.value === '') return 'missing'
  if (!isCalendarDate(draftStart.value) || !isCalendarDate(draftEnd.value)) return null
  if (draftStart.value > draftEnd.value) return 'order'
  if (draftStart.value === '9999-12-31' && draftEnd.value === '9999-12-31') return 'maxDay'
  return null
})

/** 提交被拦下的原因，按「会员编号 → 操作者编号 → 日期」的顺序显示第一条；没有问题时「查询」可用。 */
const formError = computed<string | null>(() => {
  if (memberIdInvalid.value) return '会员编号应是不以 0 开头的正整数。'
  if (operatorIdInvalid.value) return '操作者编号应是不以 0 开头的正整数。'
  if (dateError.value === 'missing') return '请填写开始和结束日期。'
  if (dateError.value === 'order') return '结束日期不能早于开始日期。'
  if (dateError.value === 'maxDay') return '起止日期不能都是 9999-12-31，请选更早的日期。'
  return null
})

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件，每个条件一段。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (props.mode === 'employee' && list.value.memberId) parts.push(`会员编号 ${list.value.memberId}`)
  if (list.value.kind !== 'all') parts.push(`种类 ${KIND_LABELS[list.value.kind]}`)
  if (props.mode === 'employee' && list.value.operatorId) parts.push(`操作者编号 ${list.value.operatorId}`)
  if (list.value.start && list.value.end) parts.push(`${list.value.start} 至 ${list.value.end}`)
  return parts
})

/** 空状态标题与说明：筛选无结果、越界空页与空库（员工与会员）各有各的说法；列表没有「订单不存在」这样的状态。 */
const emptyBeyondRange = computed(() => settled.value && !filtered.value && (data.value?.total ?? 0) > 0)
const emptyTitle = computed(() => {
  if (filtered.value) return '没有找到匹配的订单'
  if (emptyBeyondRange.value) return '这一页没有订单记录'
  return props.mode === 'member' ? '还没有订单' : '还没有销售订单'
})
const emptyMessage = computed(() => {
  if (filtered.value) return '换个条件再查，或清除筛选查看全部。'
  if (emptyBeyondRange.value) return '页码超出了范围，正在回到第 1 页。'
  return props.mode === 'member' ? '购买产品后，订单会显示在这里。' : '办理第一笔销售后，订单会显示在这里。'
})

function writeQuery(next: Partial<SaleOrderListQuery>): void {
  void router.replace({ query: toSaleOrderLocationQuery({ ...list.value, ...next }, props.mode) })
}

/** 日期与编号在点「查询」提交时生效；任何变化都回到第 1 页。发送的结束日期是界面区间的后一天（地址栏存原值）。 */
function submit(): void {
  if (formError.value !== null) return
  writeQuery({ memberId: draftMemberId.value, operatorId: draftOperatorId.value, start: draftStart.value, end: draftEnd.value, page: 1 })
}

/** 种类分段点击立即生效，带着当前草稿一起；输入还没通过校验时不提交。 */
function select(kind: OrderKindView): void {
  if (formError.value !== null) return
  writeQuery({ memberId: draftMemberId.value, operatorId: draftOperatorId.value, start: draftStart.value, end: draftEnd.value, kind: kind === 'all' ? undefined : kind, page: 1 })
}

/** 清除筛选前先清掉输入框里的草稿：只按种类筛选时地址栏变化后的 watch 不会触发未提交的草稿。 */
function clear(): void {
  draftMemberId.value = ''
  draftOperatorId.value = ''
  draftStart.value = ''
  draftEnd.value = ''
  writeQuery({ memberId: '', operatorId: '', start: '', end: '', kind: undefined, page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
