<template>
  <div class="page">
    <Scoreboard
      v-if="!isError || settled"
      label="赠卡规则"
      unit="条"
      :total="settled && data ? data.total : null"
      :page="list.page"
      :page-size="list.pageSize"
      :filters="activeFilters"
    />
    <div class="filters gift-filters" aria-label="筛选赠卡规则">
      <label class="search">
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
        <input v-model="draftTrigger" class="input num" type="search" placeholder="触发产品编号" aria-label="触发产品编号" @keyup.enter="applyFilters" >
        <kbd>回车</kbd>
      </label>
      <label class="search">
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
        <input v-model="draftReward" class="input num" type="search" placeholder="奖励产品编号" aria-label="奖励产品编号" @keyup.enter="applyFilters" >
        <kbd>回车</kbd>
      </label>
      <select class="select" :value="list.isActive === undefined ? 'all' : list.isActive ? 'true' : 'false'" aria-label="启用状态" @change="changeActive">
        <option value="all">全部</option>
        <option value="true">启用中</option>
        <option value="false">已停用</option>
      </select>
      <span class="btns">
        <button v-if="filtered" type="button" class="btn btn-quiet" @click="clearFilters">清除筛选</button>
        <button type="button" class="btn btn-secondary" @click="applyFilters">查询</button>
        <RouterLink class="btn btn-primary" :to="GIFT_RULES_NEW_PATH">新建规则</RouterLink>
      </span>
    </div>
    <p v-if="filterError" class="field__error gift-filter-error" role="alert">{{ filterError }}</p>

    <LoadingState v-if="isPending" message="正在加载赠卡规则…" />
    <ErrorState
      v-else-if="isError && !settled"
      :title="forbidden ? '没有权限查看赠卡规则' : '赠卡规则列表加载失败'"
      :message="forbidden ? '赠卡规则管理只对管理员开放。' : loadFailureMessage(error)"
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
        title="赠卡规则列表刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <EmptyState
        v-if="settled && data.items.length === 0"
        :title="filtered ? '没有符合条件的赠卡规则' : '还没有赠卡规则'"
        :message="filtered ? '调整筛选条件，或换一组编号再查。' : '用工具行的「新建规则」给课包产品建第一条赠卡规则。'"
      >
        <template v-if="filtered" #actions>
          <button type="button" class="btn btn-secondary" @click="clearFilters">清除筛选</button>
        </template>
      </EmptyState>
      <template v-else>
        <div class="table-block">
          <span v-if="isFetching" class="updating" role="status">正在更新…</span>
          <div class="sheet">
            <table class="data data--row-click gift-table">
              <thead>
                <tr>
                  <th scope="col">触发课包</th>
                  <th scope="col">奖励期限卡</th>
                  <th scope="col">奖励</th>
                  <th scope="col">版本</th>
                  <th scope="col">状态</th>
                  <th scope="col">操作</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in data.items" :key="row.id" @click="openDetail(row.id)">
                  <td class="c-trigger" data-label="触发课包">
                    <RouterLink class="name" :to="productDetailPath('lesson-package', row.triggerProductId)" @click.stop>{{ triggerNameOf(row) }}</RouterLink>
                  </td>
                  <td class="c-reward" data-label="奖励期限卡">
                    <RouterLink class="name" :to="productDetailPath('gym-card', row.rewardGymCardProductId)" @click.stop>{{ rewardNameOf(row) }}</RouterLink>
                  </td>
                  <td class="c-terms" data-label="奖励">{{ giftTermsText(row) }}</td>
                  <td class="num c-version" data-label="版本">{{ row.version }}</td>
                  <td class="c-active" data-label="状态"><span class="badge" :class="row.isActive ? 'badge-ok' : 'badge-off'">{{ row.isActive ? '启用中' : '已停用' }}</span></td>
                  <td class="c-actions" data-label="操作">
                    <RouterLink class="btn btn-secondary" :to="giftRuleDetailPath(row.id)" @click.stop>详情</RouterLink>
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
          noun="条规则"
          :page-size-options="PAGE_SIZES"
          @update:page="writeQuery({ page: $event })"
          @update:page-size="writeQuery({ pageSize: $event, page: 1 })"
        />
        <p class="footnote">一个课包产品的各次替换都在这里各占一行。产品名称来自产品列表，<template v-if="directoryFailed">暂时无法聚合，先显示编号。</template><template v-else>目录未收录的编号直接显示编号。</template></p>
      </template>
    </template>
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
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import Scoreboard from '../../../../shared/components/Scoreboard.vue'
import { ApiError, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../../shared/api/types'
import { roleHome } from '../../../../shared/navigation'
import { productDetailPath, PAGE_SIZES } from '../../listQuery'
import { giftRuleDetailPath, GIFT_RULES_NEW_PATH, hasGiftRuleFilters, parseGiftRuleListQuery, toGiftRuleListParams, toGiftRuleLocationQuery, type GiftRuleListState } from '../listQuery'
import { giftTermsText, isGiftRulePage, malformedGiftRuleView, useGiftRulesApi, useProductDirectory, type GiftRuleView } from '../api'

const api = useGiftRulesApi()
const route = useRoute()
const router = useRouter()
const { auth } = useAppContext()
// 查询键带上当前账号：页面挂载时路由守卫已经恢复了身份，切换账号会卸载本页并清空缓存。
const owner = auth.actor?.accountId ?? 'anonymous'

/** 筛选与分页以地址栏为准，刷新和分享链接都能还原同一页。 */
const list = computed<GiftRuleListState>(() => parseGiftRuleListQuery(route.query))
const filtered = computed(() => hasGiftRuleFilters(list.value))
const params = computed(() => toGiftRuleListParams(list.value))

const { data, isPending, isError, error, isFetching, isPlaceholderData, refetch } = useQuery({
  queryKey: computed(() => ['gift-rules', owner, 'list', params.value]),
  queryFn: async ({ queryKey, signal }) => {
    const query = queryKey[3] as typeof params.value
    const page = await api.listGiftRules(query, signal)
    if (!isGiftRulePage(page)) throw malformedGiftRuleView()
    return page
  },
  placeholderData: keepPreviousData,
})

/** 当前查询已经拿到自己的结果；翻页或改条件期间 data 是上一页的占位数据，不能拿它下「空库」这类结论。 */
const settled = computed(() => data.value !== undefined && !isPlaceholderData.value)
const forbidden = computed(() => isError.value && error.value instanceof ApiError && error.value.status === 403)

/**
 * 地址栏里的页码超出范围（手改地址栏、收藏的链接在数据变少后打开）时回到第 1 页，不停在一张空页上。
 * 只 watch data：筛选变化不会触发它，页码从 list 读；只对当前查询的完整结果生效，占位的空结果不算。
 * immediate：挂载时就可能直接命中缓存里的越界空结果，之后数据引用不变，不立即检查一次就回不去。
 */
watch(data, (value) => {
  if (value && settled.value && value.items.length === 0 && list.value.page > 1) writeQuery({ page: 1 })
}, { immediate: true })

/** 产品名称与状态从产品目录聚合；失败时降级显示编号，不阻塞规则列表。 */
const { products: directory, failed: directoryFailed } = useProductDirectory()

function triggerNameOf(row: GiftRuleView): string {
  return directory.value.get(row.triggerProductId)?.name ?? `编号 ${row.triggerProductId}`
}

function rewardNameOf(row: GiftRuleView): string {
  return directory.value.get(row.rewardGymCardProductId)?.name ?? `编号 ${row.rewardGymCardProductId}`
}

/** 记分牌第三格的筛选摘要，只复述地址栏里已有的条件。 */
const activeFilters = computed(() => {
  const parts: string[] = []
  if (list.value.triggerProductId) parts.push(`触发产品 ${list.value.triggerProductId}`)
  if (list.value.rewardGymCardProductId) parts.push(`奖励产品 ${list.value.rewardGymCardProductId}`)
  if (list.value.isActive !== undefined) parts.push(list.value.isActive ? '启用中' : '已停用')
  return parts
})

/** 两个编号输入框是草稿，回车或点「查询」才应用；地址栏变化（前进后退、清除筛选）时同步。 */
const draftTrigger = ref(list.value.triggerProductId)
const draftReward = ref(list.value.rewardGymCardProductId)
watch(() => list.value.triggerProductId, value => { draftTrigger.value = value })
watch(() => list.value.rewardGymCardProductId, value => { draftReward.value = value })

/** 编号草稿非空但不合法时的提示；合法（或为空）时清除。 */
const filterError = computed(() => {
  for (const raw of [draftTrigger.value.trim(), draftReward.value.trim()]) {
    if (raw && !isEntityId(raw)) return '产品编号应是不以 0 开头的正整数，请修改后再查询。'
  }
  return null
})

function writeQuery(next: Partial<GiftRuleListState>): void {
  void router.replace({ query: toGiftRuleLocationQuery({ ...list.value, ...next }) })
}

/** 应用筛选：编号草稿不合法时保留草稿与提示，不写入地址栏。 */
function applyFilters(): void {
  const trigger = draftTrigger.value.trim()
  const reward = draftReward.value.trim()
  if ((trigger && !isEntityId(trigger)) || (reward && !isEntityId(reward))) return
  writeQuery({ triggerProductId: trigger, rewardGymCardProductId: reward, page: 1 })
}

function changeActive(event: Event): void {
  const value = (event.target as HTMLSelectElement).value
  writeQuery({ isActive: value === 'all' ? undefined : value === 'true', page: 1 })
}

function clearFilters(): void {
  draftTrigger.value = ''
  draftReward.value = ''
  writeQuery({ triggerProductId: '', rewardGymCardProductId: '', isActive: undefined, page: 1 })
}

function openDetail(ruleId: EntityId): void {
  void router.push(giftRuleDetailPath(ruleId))
}
</script>
