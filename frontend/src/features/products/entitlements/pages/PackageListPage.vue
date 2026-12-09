<template>
  <div class="page">
    <!-- 员工视角未定位会员：左栏选会员，右栏提示；member 视角直接查本人 -->
    <div v-if="isStaff && !list.memberId" class="entitlements-layout">
      <div class="sheet entitlements-picker">
        <h2 class="entitlements-picker__title">选择会员</h2>
        <p class="entitlements-picker__hint">按编号直接查询，或按姓名关键字搜索后选择；也可以从会员详情页进入。</p>
        <MemberPicker :search-members="searchMembers" submit-label="查询该会员" @select="selectMember" />
      </div>
      <EmptyState title="先选择会员" message="选择会员后查询该会员的私教课包。" />
    </div>
    <template v-else>
      <Scoreboard
        v-if="!isError || settled"
        label="课包"
        unit="个"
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
          noun="我的课包"
          :status="list.status"
          :valid-on="list.validOn"
          :expires-before="list.expiresBefore"
          :show-clear="filtered"
          @apply="applyFilters"
          @clear="clearFilters"
        />
        <div class="entitlements-main">
          <LoadingState v-if="isPending" :message="`正在加载${stateNoun}…`" />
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
                  <table class="data entitlement-table" :class="{ 'data--row-click': true }">
                    <thead>
                      <tr>
                        <th class="c-name" scope="col">名称</th>
                        <th class="c-lessons" scope="col">总课节</th>
                        <th class="c-balance" scope="col">余额</th>
                        <th class="c-validity" scope="col">有效期</th>
                        <th class="c-status" scope="col">状态</th>
                        <th class="c-actions" scope="col">操作</th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr v-for="row in data.items" :key="row.id" :class="{ 'is-clickable': true }" @click="open(row.id)">
                        <td class="c-name" data-label="名称">
                          <RouterLink class="name" :to="packageDetailPath(row.id)" @click.stop>{{ row.name }}</RouterLink>
                        </td>
                        <td class="c-lessons num" data-label="总课节">{{ row.totalLessons }}</td>
                        <!-- 三分类互斥展示：可用、占用与已消耗各算各的；可用由服务端计算，已消耗是总数减剩余 -->
                        <td class="c-balance" data-label="余额">
                          <span class="entitlement-balance"><span class="num">{{ row.availableLessons }}</span> 可用</span>
                          <span class="entitlement-balance"><span class="num">{{ row.reservedLessons }}</span> 占用</span>
                          <span class="entitlement-balance"><span class="num">{{ row.totalLessons - row.remainingLessons }}</span> 已消耗</span>
                        </td>
                        <td class="c-validity num" data-label="有效期">
                          <template v-if="row.validUntil">{{ row.validFrom }} ～ {{ row.validUntil }}</template>
                          <template v-else>{{ row.validFrom }} 起，无截止日期</template>
                        </td>
                        <td class="c-status" data-label="状态"><EntitlementStatusBadge :status="row.status" /></td>
                        <td class="c-actions" data-label="操作">
                          <RouterLink class="btn btn-quiet" :to="packageDetailPath(row.id)" @click.stop>详情</RouterLink>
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
                noun="个课包"
                :page-size-options="PAGE_SIZES"
                @update:page="changePage"
                @update:page-size="changePageSize"
              />
            </template>
          </template>
        </div>
      </div>
    </template>
    <p class="footnote">时间按浏览器时区显示。</p>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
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
import { invalidEntitlementResponse, isLessonPackagePage, useEntitlementApi } from '../api'
import type { LessonPackageListParams, LessonPackageView } from '../api'
import EntitlementFilters, { type EntitlementFilterDraft } from '../components/EntitlementFilters.vue'
import EntitlementStatusBadge from '../components/EntitlementStatusBadge.vue'
import {
  PAGE_SIZES, hasEntitlementFilters, packageDetailPath, parseEntitlementListQuery,
  toEntitlementLocationQuery, toPackageListParams, type EntitlementListQuery,
} from '../listQuery'

/**
 * 私教课包列表页。member 视角查本人；员工视角先定位会员（MemberPicker 或地址栏 `memberId`），
 * 再按状态与日期筛选。筛选与分页以地址栏为准。
 */
const api = useEntitlementApi()
const memberApi = useMemberApi()
const route = useRoute()
const router = useRouter()
const actor = useAppContext().auth.actor
const owner = computed(() => actor?.accountId ?? 'anonymous')
// 会员只能看本人（Service 收敛），员工按编号定位；教练进不了本路由。
const isStaff = computed(() => actor?.role === 'receptionist' || actor?.role === 'admin')

const filters = ref<InstanceType<typeof EntitlementFilters> | null>(null)

const list = computed<EntitlementListQuery>(() => parseEntitlementListQuery(route.query, 'packages', isStaff.value ? 'staff' : 'member'))
const filtered = computed(() => hasEntitlementFilters(list.value, 'packages'))
const params = computed<LessonPackageListParams>(() => toPackageListParams(list.value))

const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['lesson-packages', owner, params],
  queryFn: async ({ queryKey, signal }): Promise<Page<LessonPackageView>> => {
    const requested = queryKey[2] as LessonPackageListParams
    const page = await api.listPackages(requested, signal)
    if (!isLessonPackagePage(page)) throw invalidEntitlementResponse()
    return page
  },
  placeholderData: keepPreviousData,
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)

/** 加载与失败文案的名词：会员视角是「我的课包」，员工视角替会员查，不带「我的」。 */
const stateNoun = computed(() => (isStaff.value ? '课包' : '我的课包'))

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

const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.status !== 'all') parts.push(list.value.status === 'active' ? '状态：生效中' : '状态：已作废')
  if (list.value.validOn) parts.push(`生效于 ${list.value.validOn}`)
  if (list.value.expiresBefore) parts.push(`到期早于 ${list.value.expiresBefore}`)
  return parts
})

const emptyTitle = computed(() => (filtered.value ? '没有符合筛选条件的课包' : '还没有课包'))
const emptyMessage = computed(() => {
  if (filtered.value) return '换个条件再查，或清除筛选查看全部。'
  if (isStaff.value) return list.value.memberId ? '该会员购买私教课包后会显示在这里。' : '还没有课包记录。'
  return '购买私教课包后在这里展示。'
})

function writeQuery(next: Partial<EntitlementListQuery>): void {
  void router.replace({ query: toEntitlementLocationQuery({ ...list.value, ...next }, 'packages') })
}

function applyFilters(draft: EntitlementFilterDraft): void {
  writeQuery({ status: draft.status, validOn: draft.validOn, expiresBefore: draft.expiresBefore, page: 1 })
}

function clearFilters(): void {
  writeQuery({ status: 'all', validOn: '', expiresBefore: '', page: 1 })
}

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

function open(packageId: string): void {
  void router.push(packageDetailPath(packageId))
}
</script>
