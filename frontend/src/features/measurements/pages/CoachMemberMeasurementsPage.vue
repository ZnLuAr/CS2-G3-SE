<template>
  <div class="page">
    <!-- 编号入口态（过渡入口 /coach/measurements，无路由参数）：输入会员编号进入完整页面；回车等同于点「进入」 -->
    <form v-if="!hasParam" class="sheet form" aria-label="会员编号入口" @submit.prevent="enter">
      <p class="form__legend">教练课表上线前，请从会员的预约记录中获取会员编号。</p>
      <FormField id="entry-member" label="会员编号" required :error="entryError">
        <template #default="{ id, invalid, required, describedby }">
          <input
            :id="id"
            v-model="entryId"
            class="input"
            type="text"
            inputmode="numeric"
            name="memberId"
            autocomplete="off"
            :aria-invalid="invalid"
            :aria-required="required"
            :aria-describedby="describedby"
          />
        </template>
      </FormField>
      <div class="form__actions">
        <button type="submit" class="btn btn-primary">进入</button>
      </div>
    </form>

    <template v-else>
      <!-- 路由参数不合法：不发请求，给可读错误与返回入口 -->
      <ErrorState v-if="memberId === undefined" title="会员编号不正确" message="会员编号应是不以 0 开头的正整数，请从入口重新进入。">
        <template #actions>
          <RouterLink class="btn btn-secondary" to="/coach/measurements">返回入口</RouterLink>
        </template>
      </ErrorState>
      <template v-else>
        <RouterLink class="back" to="/coach/measurements">返回会员体测</RouterLink>

        <!-- 只有替换式错误态才撤掉记分牌；后台刷新失败时列表与分页保留 -->
        <Scoreboard
          v-if="!listError || settled"
          label="体测记录"
          unit="条"
          :total="settled && data ? data.total : null"
          :page="list.page"
          :page-size="list.pageSize"
          :filters="[`会员 ${memberId}`]"
        />
        <!-- 数据级越权时录入表单一并撤掉：403 是替换式错误态，页面上不留可编辑控件 -->
        <MeasurementRecordForm v-if="!forbidden" :member-id="memberId" @compare-with="record => compareRef?.selectRecord(record)" />
        <!-- 数据级越权（教练无授权、前台/管理员误入）单独成替换式错误态，给返回首页动作 -->
        <ErrorState v-if="forbidden" title="无法查看体测记录" :message="failureMessage">
          <template #actions>
            <RouterLink class="btn btn-secondary" :to="roleHome.coach">返回首页</RouterLink>
          </template>
        </ErrorState>
        <LoadingState v-else-if="isPending" message="正在加载体测记录…" />
        <ErrorState
          v-else-if="listError && !settled"
          title="无法查看体测记录"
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
            v-else-if="settled && data.items.length === 0 && list.page === 1"
            title="这名会员还没有可见的体测记录"
            message="为他完成一节有效课程后可以录入体测。"
          />
          <template v-else>
            <div class="table-block">
              <span v-if="isFetching" class="updating" role="status">正在更新…</span>
              <div class="sheet">
                <MeasurementTable :rows="data.items" :show-member="true" />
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
            <MeasurementCompare ref="compareRef" :member-id="memberId" :owner="owner" />
            <p class="footnote">时间按浏览器时区显示。</p>
          </template>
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
import FormField from '../../../shared/components/FormField.vue'
import LoadingState from '../../../shared/components/LoadingState.vue'
import PaginationBar from '../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../shared/components/Scoreboard.vue'
import { ApiError, loadFailureMessage } from '../../../shared/api/errors'
import { roleHome } from '../../../shared/navigation'
import { useMeasurementApi, type MeasurementListParams } from '../api'
import { PAGE_SIZES, memberIdParam, parseListQuery, toLocationQuery, type MeasurementListQuery } from '../listQuery'
import MeasurementTable from '../components/MeasurementTable.vue'
import MeasurementCompare from '../components/MeasurementCompare.vue'
import MeasurementRecordForm from '../components/MeasurementRecordForm.vue'

const api = useMeasurementApi()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = auth.actor?.accountId ?? 'anonymous'

/** 两条 coach 路由共用本组件：路由参数存在走完整页面，缺失（/coach/measurements）走编号入口。 */
const hasParam = computed(() => route.params.memberId !== undefined)
const memberId = computed(() => memberIdParam(route.params.memberId))

const entryId = ref('')
const entryError = ref<string | undefined>(undefined)

/** 编号入口的「进入」：合法时替换地址进入完整页面；不合法在字段下报错。 */
function enter(): void {
  const value = memberIdParam(entryId.value.trim())
  if (value === undefined) {
    entryError.value = '会员编号应是不以 0 开头的正整数。'
    return
  }
  entryError.value = undefined
  void router.replace(`/coach/members/${value}/measurements`)
}

watch(entryId, () => { entryError.value = undefined })

/** 分页以地址栏为准。 */
const list = computed<MeasurementListQuery>(() => parseListQuery(route.query))
const params = computed<MeasurementListParams>(() => ({
  memberId: memberId.value!, page: list.value.page, pageSize: list.value.pageSize,
}))
const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: ['measurements', owner, 'list', params],
  queryFn: ({ queryKey, signal }) => api.listMeasurements(queryKey[3] as MeasurementListParams, signal),
  placeholderData: keepPreviousData,
  // 编号不合法或入口态时不发请求。
  enabled: computed(() => memberId.value !== undefined),
})

const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
const listError = computed(() => isError.value && memberId.value !== undefined)
/** 数据级越权（教练无授权、前台/管理员误入）单独成错误态，给返回首页动作。 */
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)
const failureMessage = computed(() => {
  const err = error.value
  return loadFailureMessage(err)
})

/** 地址栏里的页码超出范围时回到第 1 页。 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

const compareRef = ref<InstanceType<typeof MeasurementCompare> | null>(null)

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
