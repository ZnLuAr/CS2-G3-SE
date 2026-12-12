<template>
  <div class="page">
    <!-- 员工视角未定位会员：左栏选会员，右栏提示；member 视角直接查本人 -->
    <div v-if="isStaff && !list.memberId" class="entitlements-layout">
      <div class="entitlements-picker">
        <h2 class="entitlements-picker__title">选择会员</h2>
        <p class="entitlements-picker__hint">按编号直接查询，或按姓名关键字搜索后选择；也可以从会员详情页进入。</p>
        <MemberPicker :search-members="searchMembers" submit-label="查询该会员" @select="selectMember" />
      </div>
      <EmptyState title="先选择会员" message="选择会员后查询该会员的健身卡。" />
    </div>
    <template v-else>
      <Scoreboard
        v-if="!isError || settled"
        label="健身卡"
        unit="张"
        :total="settled && data ? data.total : null"
        :page="list.page"
        :page-size="list.pageSize"
        :filters="activeFilters"
      />
      <!-- 员工视角的会员上下文：h1 是顶栏的路由标题，这里补定位对象与更换入口 -->
      <div v-if="isStaff" class="sheet entitlements-context">
        <span>会员：<strong>{{ memberLabel }}</strong></span>
        <button type="button" class="btn btn-quiet" @click="changeMember">更换会员</button>
      </div>
      <div class="entitlements-layout">
        <EntitlementFilters
          ref="filters"
          class="entitlements-side"
          :noun="stateNoun"
          :kind="list.kind"
          :status="list.status"
          :origin-kind="list.originKind"
          :valid-on="list.validOn"
          :expires-before="list.expiresBefore"
          with-kind
          with-origin-kind
          :show-clear="filtered"
          @apply="applyFilters"
          @clear="clearFilters"
        />
        <div class="entitlements-main">
          <LoadingState v-if="isPending" :message="`正在加载${stateNoun}…`" />
          <!-- 当前查询还没有自己的结果（首次加载、翻页或改条件）就失败：整页替换为错误态 -->
          <ErrorState
            v-else-if="isError && !settled"
            :title="`${stateNoun}加载失败`"
            :message="loadFailureMessage(error)"
            retryable
            retry-label="重试"
            @retry="refetch()"
          />
          <template v-else-if="data">
            <ErrorState
              v-if="isError"
              :title="`${stateNoun}刷新失败`"
              :message="loadFailureMessage(error)"
              retryable
              retry-label="重试"
              @retry="refetch()"
            />
            <EmptyState v-if="settled && data.items.length === 0" :title="emptyTitle" :message="emptyMessage">
              <template #actions>
                <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearAllFilters">清除筛选</button>
              </template>
            </EmptyState>
            <template v-else>
              <div class="table-block">
                <span v-if="isFetching" class="updating" role="status">正在更新…</span>
                <div class="sheet">
                  <GymCardTable :rows="data.items" clickable />
                </div>
              </div>
              <PaginationBar
                :page="data.page"
                :page-size="data.pageSize"
                :total="data.total"
                noun="张卡"
                :page-size-options="PAGE_SIZES"
                @update:page="changePage"
                @update:page-size="changePageSize"
              />
              <p class="footnote">时间按浏览器时区显示。</p>
            </template>
          </template>
        </div>
      </div>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import MemberPicker, { type MemberPickerOption } from '../../../../shared/components/MemberPicker.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import { isMemberView, useMemberApi } from '../../../members/api'
import type { Page } from '../../../../shared/api/types'
import { invalidEntitlementResponse, isGymCardPage, useEntitlementApi } from '../api'
import type { GymCardListParams, GymCardView } from '../api'
import EntitlementFilters, { type EntitlementFilterDraft } from '../components/EntitlementFilters.vue'
import GymCardTable from '../components/GymCardTable.vue'
import {
  PAGE_SIZES, hasEntitlementFilters, parseEntitlementListQuery, toEntitlementLocationQuery,
  toGymCardListParams, type EntitlementListQuery,
} from '../listQuery'

/**
 * 健身卡列表页。member 视角查本人；员工视角先定位会员（MemberPicker 或地址栏 `memberId`，
 * 例如从会员详情页的链接进入），再按种类、状态、来源与日期筛选。筛选与分页以地址栏为准。
 */
const api = useEntitlementApi()
const memberApi = useMemberApi()
const route = useRoute()
const router = useRouter()
const actor = useAppContext().auth.actor
// 查询键带上当前账号：切换账号会卸载本页并清空缓存。
const owner = computed(() => actor?.accountId ?? 'anonymous')
// 会员只能看本人（Service 收敛），员工按编号定位；教练进不了本路由。
const isStaff = computed(() => actor?.role === 'receptionist' || actor?.role === 'admin')

const filters = ref<InstanceType<typeof EntitlementFilters> | null>(null)

/** 筛选与分页从地址栏解析；无效值静默回落。 */
const list = computed<EntitlementListQuery>(() => parseEntitlementListQuery(route.query, 'cards', isStaff.value ? 'staff' : 'member'))
const filtered = computed(() => hasEntitlementFilters(list.value, 'cards'))
const params = computed<GymCardListParams>(() => toGymCardListParams(list.value))

// 2xx 响应体先过形状校验：不过就按读取失败处理，不渲染残缺内容。
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['gym-cards', owner, params],
  queryFn: async ({ queryKey, signal }): Promise<Page<GymCardView>> => {
    const requested = queryKey[2] as GymCardListParams
    const page = await api.listGymCards(requested, signal)
    if (!isGymCardPage(page)) throw invalidEntitlementResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/** 加载与失败文案的名词：会员视角是「我的健身卡」，员工视角替会员查，不带「我的」。 */
const stateNoun = computed(() => (isStaff.value ? '健身卡' : '我的健身卡'))

// 地址栏里的页码超出范围时回到第 1 页，不停在一张空页上。
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 员工视角的会员名称：列表标题上下文用；查不到时回落「会员 编号」。 */
const scopedMemberId = computed(() => list.value.memberId)
const { data: memberData } = useQuery({
  queryKey: ['member', owner, scopedMemberId],
  queryFn: async ({ queryKey, signal }) => {
    const memberId = queryKey[2] as string
    const view = await memberApi.getMember(memberId, signal)
    return isMemberView(view) ? view : null
  },
  enabled: computed(() => isStaff.value && scopedMemberId.value !== ''),
})
const memberLabel = computed(() => (memberData.value ? `${memberData.value.name}（编号 ${list.value.memberId}）` : `会员 ${list.value.memberId}`))

/** MemberPicker 的候选搜索：复用会员列表接口，按姓名关键字取前 10 条。 */
async function searchMembers(keyword: string): Promise<MemberPickerOption[]> {
  const page = await memberApi.listMembers({ page: 1, pageSize: 10, keyword })
  return page.items.filter(item => isMemberView(item))
}

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.kind !== 'all') parts.push(list.value.kind === 'duration' ? '种类：期限卡' : '种类：次卡')
  if (list.value.status !== 'all') parts.push(list.value.status === 'active' ? '状态：生效中' : '状态：已作废')
  if (list.value.originKind !== 'all') parts.push(list.value.originKind === 'purchase' ? '来源：购买' : '来源：赠送')
  if (list.value.validOn) parts.push(`生效于 ${list.value.validOn}`)
  if (list.value.expiresBefore) parts.push(`到期早于 ${list.value.expiresBefore}`)
  return parts
})

const emptyTitle = computed(() => (filtered.value ? '没有符合筛选条件的健身卡' : '还没有健身卡'))
const emptyMessage = computed(() => {
  if (filtered.value) return '换个条件再查，或清除筛选查看全部。'
  if (isStaff.value) return list.value.memberId ? '该会员购买产品后，健身卡会显示在这里。' : '还没有健身卡记录。'
  return '购买产品后在这里展示。'
})

function writeQuery(next: Partial<EntitlementListQuery>): void {
  void router.replace({ query: toEntitlementLocationQuery({ ...list.value, ...next }, 'cards') })
}

/** 日期在点「查询」提交时生效；分段条件点击立即生效；任何变化都回到第 1 页。 */
function applyFilters(draft: EntitlementFilterDraft): void {
  writeQuery({ kind: draft.kind, status: draft.status, originKind: draft.originKind, validOn: draft.validOn, expiresBefore: draft.expiresBefore, page: 1 })
}

function clearFilters(): void {
  writeQuery({ kind: 'all', status: 'all', originKind: 'all', validOn: '', expiresBefore: '', page: 1 })
}

/** 空状态里的「清除筛选」与筛选面板自己的清除走同一条路：先清输入框里的日期草稿再清地址栏条件。 */
function clearAllFilters(): void {
  if (filters.value) filters.value.clear()
  else clearFilters()
}

function selectMember(memberId: string): void {
  writeQuery({ memberId, page: 1 })
}

function changeMember(): void {
  writeQuery({ memberId: '', page: 1 })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
