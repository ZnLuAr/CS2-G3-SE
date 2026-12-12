<template>
  <div class="page">
    <ErrorState v-if="noProfile" title="无法查看体测记录" message="当前账号尚未关联会员档案。">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="roleHome.member">返回首页</RouterLink>
      </template>
    </ErrorState>
    <template v-else>
      <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时列表与分页保留 -->
      <Scoreboard
        v-if="!listError || settled"
        label="体测记录"
        unit="条"
        :total="settled && data ? data.total : null"
        :page="list.page"
        :page-size="list.pageSize"
        :filters="['本人']"
      />
      <LoadingState v-if="isPending" message="正在加载体测记录…" />
      <ErrorState
        v-else-if="listError && !settled"
        title="体测记录加载失败"
        :message="failureMessage"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <template v-else-if="data">
        <ErrorState
          v-if="listError"
          title="体测记录刷新失败"
          :message="failureMessage"
          retryable
          retry-label="重试"
          @retry="refetch()"
        />
        <EmptyState
          v-if="settled && data.items.length === 0 && list.page === 1"
          title="还没有体测记录"
          message="完成第一次体测后，这里会显示身高、体重和体脂的变化。"
        />
        <template v-else>
          <div class="table-block">
            <span v-if="isFetching" class="updating" role="status">正在更新…</span>
            <div class="sheet">
              <MeasurementTable :rows="data.items" />
            </div>
          </div>
          <PaginationBar
            :page="data.page"
            :page-size="data.pageSize"
            :total="data.total"
            noun="条记录"
            :page-size-options="PAGE_SIZES"
            @update:page="changePage"
            @update:page-size="changePageSize"
          />
          <!-- 对比区只随非空列表出现：零条记录时空态已交代下一步；只有一条时对比区照常给「记录不足」提示 -->
          <MeasurementCompare :member-id="memberId!" :owner="owner" />
          <p class="footnote">时间按浏览器时区显示。</p>
        </template>
      </template>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { keepPreviousData, useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import EmptyState from '../../../shared/components/EmptyState.vue'
import ErrorState from '../../../shared/components/ErrorState.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import { roleHome } from '../../../shared/navigation'
import { useMeasurementApi, type MeasurementListParams } from '../api'
import { PAGE_SIZES, parseListQuery, toLocationQuery, type MeasurementListQuery } from '../listQuery'
import MeasurementTable from '../components/MeasurementTable.vue'
import MeasurementCompare from '../components/MeasurementCompare.vue'

const api = useMeasurementApi()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = auth.actor?.accountId ?? 'anonymous'

/** 会员只查本人：编号取账号关联的会员档案，未关联时不发请求。 */
const memberId = computed<EntityId | undefined>(() => {
  const own = auth.actor?.memberId
  return isEntityId(own) ? own : undefined
})
const noProfile = computed(() => memberId.value === undefined)

/** 分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<MeasurementListQuery>(() => parseListQuery(route.query))
const params = computed<MeasurementListParams>(() => ({
  memberId: memberId.value!, page: list.value.page, pageSize: list.value.pageSize,
}))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['measurements', owner, 'list', params],
  queryFn: ({ queryKey, signal }) => api.listMeasurements(queryKey[3] as MeasurementListParams, signal),
  placeholderData: keepPreviousData,
  enabled: computed(() => memberId.value !== undefined),
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
const listError = computed(() => isError.value && memberId.value !== undefined)
const failureMessage = computed(() => {
  const err = error.value
  if (err instanceof ApiError && err.status === 403) return err.payload.message
  return loadFailureMessage(err)
})

/** 地址栏里的页码超出范围时回到第 1 页，不停在一张空页上。 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

function writeQuery(next: Partial<MeasurementListQuery>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

function changePage(page: number): void {
  writeQuery({ page })
}

function changePageSize(pageSize: number): void {
  writeQuery({ pageSize, page: 1 })
}
</script>
