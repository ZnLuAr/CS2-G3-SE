<template>
  <div class="page">
    <!-- 未定位会员：左栏选会员，右栏提示；地址栏 ?memberId= 或会员详情页链接可直接进入 -->
    <div v-if="memberId === ''" class="entitlements-layout">
      <div class="sheet entitlements-picker">
        <h2 class="entitlements-picker__title">选择会员</h2>
        <p class="entitlements-picker__hint">按编号直接定位，或按姓名关键字搜索后选择。</p>
        <MemberPicker :search-members="searchMembers" submit-label="定位会员" @select="selectMember" />
      </div>
      <EmptyState title="先选择会员" message="选择会员后核实今日入场与可用来源。" />
    </div>
    <template v-else>
      <div class="sheet entitlements-context">
        <span>会员：<strong>{{ memberLabel }}</strong></span>
        <button type="button" class="btn btn-quiet" @click="changeMember">更换会员</button>
      </div>
      <div class="entitlements-layout">
        <!-- 左（0.618）：会员与资格；右（1）：今日记录与来源登记 -->
        <div class="sheet entry-side">
          <h2 class="entry-side__title">会员与资格</h2>
          <LoadingState v-if="membershipPending" message="正在查询健身资格…" />
          <ErrorState
            v-else-if="membershipFailed"
            title="资格查询失败"
            :message="loadFailureMessage(membershipError)"
            retryable
            retry-label="重试"
            @retry="membershipRefetch()"
          />
          <p v-else-if="membership" class="entry-side__summary">
            {{ membership.isMember
              ? `健身资格：生效中（可用来源 ${membership.eligibleCardIds.length} 张）`
              : '健身资格：无（没有可作为入场来源的健身卡）' }}
          </p>
          <RouterLink class="entry-side__link" :to="cardsLink">查看该会员的健身卡</RouterLink>
        </div>
        <div class="entry-main">
          <LoadingState v-if="todayPending" message="正在查询今日入场…" />
          <ErrorState
            v-else-if="todayFailed"
            title="今日入场查询失败"
            :message="loadFailureMessage(todayError)"
            retryable
            retry-label="重试"
            @retry="todayRefetch()"
          />
          <template v-else-if="today !== undefined">
            <EntryOutcomeCard v-if="today !== null" title="今日已入场" :view="today">
              <p class="entry-outcome__hint">同日重复登记返回这条首次记录，不再扣次。</p>
            </EntryOutcomeCard>
            <template v-else>
              <LoadingState v-if="cardsPending" message="正在加载可用来源…" />
              <ErrorState
                v-else-if="cardsFailed"
                title="可用来源加载失败"
                :message="loadFailureMessage(cardsError)"
                retryable
                retry-label="重试"
                @retry="cardsRefetch()"
              />
              <template v-else-if="cards">
                <ErrorState
                  v-if="membershipFailed"
                  title="资格查询失败"
                  message="可用来源按资格筛选，请先重试资格查询。"
                  retryable
                  retry-label="重试"
                  @retry="membershipRefetch()"
                />
                <EmptyState
                  v-else-if="options.length === 0"
                  title="今天没有可用的入场来源"
                  message="该会员没有可作为入场来源的生效健身卡。"
                />
                <EntrySourcePicker v-else v-model="selectedKey" :options="options" />
                <!-- 预约单元的查询接口合入前，当日预约来源保持占位说明。 -->
                <p class="entry-bookings__hint">当日预约来源需要预约查询接口（相关功能未实现），暂不能选择。</p>
              </template>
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
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import MemberPicker, { type MemberPickerOption } from '../../../../shared/components/MemberPicker.vue'
import { loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId, type Page } from '../../../../shared/api/types'
import { formatDate } from '../../../../shared/format'
import { isMemberView, useMemberApi } from '../../../members/api'
import {
  invalidEntitlementResponse, isGymCardPage, isGymMembershipView, useEntitlementApi,
  type GymCardListParams, type GymCardView,
} from '../../../products/entitlements/api'
import { invalidEntryResponse, isEntryView, useEntryApi, type EntryView } from '../api'
import EntrySourcePicker, { type EntrySourceOption } from '../components/EntrySourcePicker.vue'
import EntryOutcomeCard from '../components/EntryOutcomeCard.vue'

/**
 * 入场登记页：前台与管理员先定位会员（MemberPicker 或地址栏 `memberId`），
 * 再核实今日记录与可用来源；同日已有记录时只展示首次记录，不再提供登记表单。
 */
const entryApi = useEntryApi()
const entitlementApi = useEntitlementApi()
const memberApi = useMemberApi()
const route = useRoute()
const router = useRouter()
const actor = useAppContext().auth.actor
// 查询键带上当前账号：切换账号会卸载本页并清空缓存。
const owner = computed(() => actor?.accountId ?? 'anonymous')

/** 地址栏里的会员编号；无效值静默回落为未选择。 */
const memberId = computed<EntityId | ''>(() => {
  const raw = route.query.memberId
  const value = Array.isArray(raw) ? raw[0] : raw
  return typeof value === 'string' && isEntityId(value) ? value : ''
})

// 员工视角的会员名称：上下文条用；查不到时回落「会员 编号」。
const { data: memberData } = useQuery({
  queryKey: ['member', owner, memberId],
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[2] as string
    const view = await memberApi.getMember(id, signal)
    return isMemberView(view) ? view : null
  },
  enabled: computed(() => memberId.value !== ''),
})
const memberLabel = computed(() => (memberData.value ? `${memberData.value.name}（编号 ${memberId.value}）` : `会员 ${memberId.value}`))

/** 会员健身资格：`businessDate` 不带按门店时区当天（后端默认），本页不提供日期选择。 */
const {
  data: membership, isPending: membershipPending, isError: membershipFailed,
  error: membershipError, refetch: membershipRefetch,
} = useQuery({
  queryKey: ['gym-membership', owner, memberId, 'today'],
  queryFn: async ({ queryKey, signal }) => {
    const id = queryKey[2] as EntityId
    const view = await entitlementApi.getGymMembership(id, undefined, signal)
    if (!isGymMembershipView(view)) throw invalidEntitlementResponse()
    return view
  },
  enabled: computed(() => memberId.value !== ''),
})

/** 今日入场记录：404 已在接口适配层转成 null（今日尚未入场是正常分支）。 */
const {
  data: today, isPending: todayPending, isError: todayFailed,
  error: todayError, refetch: todayRefetch,
} = useQuery({
  queryKey: ['entry-today', owner, memberId],
  queryFn: async ({ queryKey, signal }): Promise<EntryView | null> => {
    const id = queryKey[2] as EntityId
    const view = await entryApi.getTodayEntry(id, signal)
    if (view !== null && !isEntryView(view)) throw invalidEntryResponse()
    return view
  },
  enabled: computed(() => memberId.value !== ''),
})

/** 候选卡来源：该会员生效中的卡（同键前缀与卡列表页共用缓存）。 */
const cardsParams = computed<GymCardListParams>(() => ({
  page: 1, pageSize: 100, memberId: memberId.value, status: 'active',
}))
const {
  data: cards, isPending: cardsPending, isError: cardsFailed,
  error: cardsError, refetch: cardsRefetch,
} = useQuery({
  queryKey: ['gym-cards', owner, cardsParams],
  queryFn: async ({ queryKey, signal }): Promise<Page<GymCardView>> => {
    const params = queryKey[2] as GymCardListParams
    const page = await entitlementApi.listGymCards(params, signal)
    if (!isGymCardPage(page)) throw invalidEntitlementResponse()
    return page
  },
  // 今日已有记录时右栏只展示首次记录，不需要候选来源。
  enabled: computed(() => memberId.value !== '' && today.value === null),
})

/** 与资格的 eligibleCardIds 取交集后的单选候选；资格还未知时先给空列表。 */
const options = computed<EntrySourceOption[]>(() => {
  const page = cards.value
  const eligible = membership.value
  if (!page || !eligible) return []
  const allowed = new Set(eligible.eligibleCardIds)
  return page.items
    .filter(card => allowed.has(card.id))
    .map(card => card.kind === 'duration'
      ? {
          key: `duration_gym_card:${card.id}`, kind: 'duration_gym_card' as const, id: card.id,
          name: card.name, detail: `${formatDate(card.validFrom)} ～ ${formatDate(card.validUntil)}`,
        }
      : {
          key: `visit_gym_card:${card.id}`, kind: 'visit_gym_card' as const, id: card.id,
          name: card.name, detail: `剩余 ${card.remainingEntries} / ${card.totalEntries} 次`,
          note: '入场将扣减 1 次',
        })
})

const selectedKey = ref('')
// 候选列表变化（换会员、资格刷新）后，失效的选择清掉。
watch(options, next => {
  if (selectedKey.value !== '' && !next.some(option => option.key === selectedKey.value)) selectedKey.value = ''
})

const cardsLink = computed(() => ({ path: '/entitlements/cards', query: { memberId: memberId.value } }))

/** MemberPicker 的候选搜索：复用会员列表接口，按姓名关键字取前 10 条。 */
async function searchMembers(keyword: string): Promise<MemberPickerOption[]> {
  const page = await memberApi.listMembers({ page: 1, pageSize: 10, keyword })
  return page.items.filter(item => isMemberView(item))
}

function selectMember(next: string): void {
  void router.replace({ query: { ...route.query, memberId: next } })
}

function changeMember(): void {
  selectedKey.value = ''
  const rest = { ...route.query }
  delete rest.memberId
  void router.replace({ query: rest })
}
</script>
