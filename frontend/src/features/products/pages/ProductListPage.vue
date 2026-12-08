<template>
  <div class="page">
    <Scoreboard
      v-if="!isError || settled"
      label="产品"
      unit="个"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <div class="filters product-filters" aria-label="筛选产品">
      <ProductTypeSegment :model-value="list.type" @update:model-value="changeType" />
      <label class="search">
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
        <input v-model="draftKeyword" class="input" type="search" placeholder="按名称搜索" aria-label="产品名称" :maxlength="KEYWORD_MAX_LENGTH" @keyup.enter="applyFilters" />
        <kbd>回车</kbd>
      </label>
      <select class="select" :value="list.isActive === undefined ? 'all' : list.isActive ? 'true' : 'false'" aria-label="销售状态" @change="changeActive">
        <option value="all">全部</option>
        <option value="true">销售中</option>
        <option value="false">已停售</option>
      </select>
      <span class="btns">
        <button v-if="filtered" type="button" class="btn btn-quiet" @click="clearFilters">清除筛选</button>
        <button type="button" class="btn btn-secondary" @click="applyFilters">查询</button>
        <RouterLink class="btn btn-primary" :to="productCreatePath(list.type)">新建产品</RouterLink>
      </span>
    </div>
    <LoadingState v-if="isPending" message="正在加载产品…" />
    <ErrorState
      v-else-if="isError && !settled"
      :title="forbidden ? '没有权限查看产品' : '产品列表加载失败'"
      :message="forbidden ? '产品管理只对管理员开放。' : loadFailureMessage(error)"
      :retryable="!forbidden"
      retry-label="重试"
      @retry="refetch()"
    >
      <template v-if="forbidden" #actions>
        <RouterLink class="btn btn-secondary" :to="roleHome.admin">返回首页</RouterLink>
      </template>
    </ErrorState>
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="产品列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有符合条件的产品' : '还没有产品'"
        :message="filtered ? '调整筛选条件，或新建一个产品。' : '先建一个健身房卡产品或私教课包产品。'"
      >
        <template #actions>
          <button v-if="filtered" type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
          <RouterLink v-else-if="emptyWithoutFilters" class="btn btn-secondary" :to="productCreatePath(list.type)">新建产品</RouterLink>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <table class="data data--row-click product-table">
              <thead>
                <tr>
                  <th scope="col">产品名称</th>
                  <th scope="col">种类</th>
                  <th scope="col">价格（元）</th>
                  <th scope="col">条款</th>
                  <th scope="col">销售状态</th>
                  <th scope="col"><span class="sr-only">操作</span></th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.items" :key="`${productTypeOf(row)}-${row.id}`" @click="openDetail(row)">
                  <td class="c-name"><RouterLink class="name" :to="detailPathOf(row)" @click.stop>{{ row.name }}</RouterLink></td>
                  <td class="c-kind" data-label="种类"><span class="badge badge-muted">{{ productKindLabel(row) }}</span></td>
                  <td class="num c-price" data-label="价格（元）">{{ row.price }}</td>
                  <td class="c-terms" data-label="条款">{{ productTermsText(row) }}</td>
                  <td class="c-sale"><span class="badge" :class="row.isSaleEnabled ? 'badge-ok' : 'badge-off'">{{ row.isSaleEnabled ? '销售中' : '已停售' }}</span></td>
                  <td class="c-actions"><RouterLink class="btn btn-secondary product-detail-link" :to="detailPathOf(row)" @click.stop>详情</RouterLink></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <PaginationBar
          :page="data.page"
          :page-size="data.pageSize"
          :total="data.total"
          noun="个产品"
          :page-size-options="PAGE_SIZES"
          @update:page="writeQuery({ page: $event })"
          @update:page-size="writeQuery({ pageSize: $event, page: 1 })"
        />
      </template>
    </template>
    <p class="footnote">停售的产品不再出现在可销售产品里；已售出的卡和课包不受影响。</p>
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
import { roleHome } from '../../../shared/navigation'
import type { GymCardProductView, LessonPackageProductView } from '../api'
import { productKindLabel, productTermsText, productTypeOf, useProductsApi } from '../api'
import ProductTypeSegment from '../components/ProductTypeSegment.vue'
import {
  ADMIN_PRODUCTS_PATH, KEYWORD_MAX_LENGTH, PAGE_SIZES, hasListFilters, parseListQuery,
  productCreatePath, productDetailPath, toListParams, toLocationQuery, type ProductListState,
} from '../listQuery'

const api = useProductsApi()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<ProductListState>(() => parseListQuery(route.query))
const filtered = computed(() => hasListFilters(list.value))
const params = computed(() => toListParams(list.value))

const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: computed(() => ['products', owner, list.value.type, 'list', params]),
  queryFn: async ({ queryKey, signal }) => {
    const [, , type, , query] = queryKey as [string, string, 'gym-card' | 'lesson-package', string, typeof params.value]
    const page = type === 'gym-card'
      ? await api.listGymCardProducts(query, signal)
      : await api.listLessonPackageProducts(query, signal)
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)

/** 空库且没有筛选条件：空状态里的「新建产品」是本页主按钮，工具行上的降为次按钮。 */
const emptyWithoutFilters = computed(() => settled.value && !filtered.value && data.value?.total === 0)

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  parts.push(list.value.type === 'gym-card' ? '健身房卡' : '私教课包')
  if (list.value.keyword) parts.push(`关键词「${list.value.keyword}」`)
  if (list.value.isActive !== undefined) parts.push(list.value.isActive ? '销售中' : '已停售')
  return parts
})

/** 关键词输入框是草稿，回车或点「查询」才应用；地址栏变化（前进后退、清除筛选）时同步。 */
const draftKeyword = ref(list.value.keyword)
watch(() => list.value.keyword, value => { draftKeyword.value = value })

function writeQuery(next: Partial<ProductListState>): void {
  void router.replace({ query: toLocationQuery({ ...list.value, ...next }) })
}

function applyFilters(): void {
  writeQuery({ keyword: draftKeyword.value.trim().slice(0, KEYWORD_MAX_LENGTH), page: 1 })
}

function changeActive(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  writeQuery({ isActive: value === 'all' ? undefined : value === 'true', page: 1 })
}

/** 类别切换保留关键词与销售状态，页码回到第 1 页。 */
function changeType(type: 'gym-card' | 'lesson-package'): void {
  writeQuery({ type, page: 1 })
}

function clearFilters(): void {
  draftKeyword.value = ''
  writeQuery({ keyword: '', isActive: undefined, page: 1 })
}

function detailPathOf(row: GymCardProductView | LessonPackageProductView): string {
  return productDetailPath(productTypeOf(row), row.id)
}

function openDetail(row: GymCardProductView | LessonPackageProductView): void {
  void router.push(detailPathOf(row))
}
</script>
