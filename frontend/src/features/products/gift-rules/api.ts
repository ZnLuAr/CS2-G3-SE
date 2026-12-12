import { computed, inject, type ComputedRef, type InjectionKey } from 'vue'
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import { ApiError } from '../../../shared/api/errors'
import type { ApiClient } from '../../../shared/api/client'
import { isEntityId, type EntityId, type Page } from '../../../shared/api/types'
import {
  useProductsApi,
  type GymCardProductView,
  type LessonPackageProductView,
} from '../api'

/** 激活策略：立即生效从付款当天起算；顺序接续接在会员现有期限卡之后。 */
export type GiftActivationPolicy = 'immediate' | 'append'

/** 合同 12.2.4 赠卡规则版本的 HTTP 表示；三个编号都是字符串，时间按浏览器时区显示。 */
export interface GiftRuleView {
  id: EntityId
  triggerProductId: EntityId
  rewardGymCardProductId: EntityId
  rewardQuantity: number
  activationPolicy: GiftActivationPolicy
  version: number
  isActive: boolean
  createdAt: string
  updatedAt: string
}

/** 列表查询参数；未填写的筛选项不带参数。 */
export interface GiftRuleListParams {
  page: number
  pageSize: number
  triggerProductId?: EntityId
  rewardGymCardProductId?: EntityId
  isActive?: boolean
}

export interface GiftRulePage extends Page<GiftRuleView> {}

/** 创建版本 1 的输入；触发课包产品在这一步选定，之后只能沿原规则替换。 */
export interface GiftRuleCreateInput {
  triggerProductId: EntityId
  rewardGymCardProductId: EntityId
  rewardQuantity: number
  activationPolicy: GiftActivationPolicy
}

/** 替换为新版本的输入；触发产品沿原规则，不在请求内。 */
export interface GiftRuleRevisionInput {
  rewardGymCardProductId: EntityId
  rewardQuantity: number
  activationPolicy: GiftActivationPolicy
}

function isPositiveInt(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1
}

/**
 * 判断 2xx 响应体是不是合同形状的赠卡规则视图。HTTP 客户端原样返回响应体，类型只是标注；
 * 写操作的结果在进成功态前先过这一关，空响应体或形状不对的值按结果未知处理。
 */
export function isGiftRuleView(value: unknown): value is GiftRuleView {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isEntityId(view.id)
    && isEntityId(view.triggerProductId)
    && isEntityId(view.rewardGymCardProductId)
    && isPositiveInt(view.rewardQuantity)
    && (view.activationPolicy === 'immediate' || view.activationPolicy === 'append')
    && isPositiveInt(view.version)
    && typeof view.isActive === 'boolean'
    && typeof view.createdAt === 'string'
    && typeof view.updatedAt === 'string'
}

/** 列表响应的形状校验：分页字段与元素形状逐一核对。 */
export function isGiftRulePage(value: unknown): value is GiftRulePage {
  if (!value || typeof value !== 'object') return false
  const page = value as Record<string, unknown>
  return Array.isArray(page.items) && page.items.every(isGiftRuleView)
    && typeof page.total === 'number' && Number.isInteger(page.total) && page.total >= 0
    && isPositiveInt(page.page)
    && isPositiveInt(page.pageSize)
}

/** 详情与写操作的 2xx 响应体不是合同形状的规则对象时抛出的错误：调用方按结果未知处理。 */
export function malformedGiftRuleView(): ApiError {
  return new ApiError({
    message: '服务返回的赠卡规则资料格式不正确。',
    action: 'continue',
    errorType: 'HttpError',
    requestId: null,
    recordId: null,
  }, 502)
}

export function createGiftRulesApi(client: ApiClient) {
  return {
    /** 读取接口的 signal 是 TanStack Query 给的中止信号：查询键变化或离开页面时，旧请求不再占着连接。 */
    listGiftRules: (query: GiftRuleListParams, signal?: AbortSignal) =>
      client.request<GiftRulePage>({ method: 'GET', url: '/gift-rules', params: query, signal }),
    getGiftRule: (ruleId: EntityId, signal?: AbortSignal) =>
      client.request<GiftRuleView>({ method: 'GET', url: `/gift-rules/${ruleId}`, signal }),
    /** 赠卡规则写操作不带请求编号：结果未知时调用方按触发产品或规则编号重读核对，接口不做任何重试封装。 */
    createGiftRule: (input: GiftRuleCreateInput) =>
      client.request<GiftRuleView>({ method: 'POST', url: '/gift-rules', data: input }),
    replaceGiftRule: (ruleId: EntityId, input: GiftRuleRevisionInput) =>
      client.request<GiftRuleView>({ method: 'POST', url: `/gift-rules/${ruleId}/replace`, data: input }),
    /** 启停：重复设置同一状态时后端按当前视图返回，不报错。 */
    setGiftRuleActive: (ruleId: EntityId, active: boolean) =>
      client.request<GiftRuleView>({ method: 'POST', url: `/gift-rules/${ruleId}/active`, data: { active } }),
  }
}

export type GiftRulesApi = ReturnType<typeof createGiftRulesApi>
export const giftRulesApiKey: InjectionKey<GiftRulesApi> = Symbol('giftRulesApi')

export function useGiftRulesApi(): GiftRulesApi {
  const api = inject(giftRulesApiKey)
  if (!api) throw new Error('赠卡规则 API 尚未装配')
  return api
}

/** 目录条目：两类产品的视图原样入册，条款摘要与禁选判断在组件里按视图字段做。 */
export type DirectoryEntry = GymCardProductView | LessonPackageProductView

/** 目录的条数上限保护：翻页读全时最多读 20 页（2000 条），管理数据量远小于此。 */
const DIRECTORY_MAX_PAGES = 20

/**
 * 产品目录：把两类产品的列表翻页读全，建成编号到视图的映射。规则视图只有产品编号，
 * 列表与详情页的产品名称靠它聚合，候选选择器在同一份目录上过滤。目录的查询键独立于
 * 产品列表页：列表页的键上挂着返回分页对象的查询函数，目录这边返回数组，同键会互相
 * 覆盖缓存、按对方的形状读取时出错；目录键仍在 ['products', 账号] 前缀下，产品写操作
 * 后的前缀失效照样刷新目录。聚合失败不阻塞规则功能：调用方拿不到名称时降级显示编号。
 */
export function useProductDirectory(): {
  products: ComputedRef<Map<EntityId, DirectoryEntry>>
  failed: ComputedRef<boolean>
} {
  const api = useProductsApi()
  const { auth } = useAppContext()
  const owner = auth.actor?.accountId ?? 'anonymous'

  async function readAll<T>(fetchPage: (page: number, signal?: AbortSignal) => Promise<Page<T>>): Promise<T[]> {
    const first = await fetchPage(1)
    const items: T[] = [...first.items]
    const totalPages = Math.min(Math.max(1, Math.ceil(first.total / first.pageSize)), DIRECTORY_MAX_PAGES)
    for (let page = 2; page <= totalPages; page += 1) items.push(...(await fetchPage(page)).items)
    return items
  }

  // 两把查询分别覆盖两类产品；键里的 'directory' 标记与产品列表页的 'list' 键区分开，各读各的缓存。
  const cardsQuery = useQuery({
    queryKey: ['products', owner, 'gym-card', 'directory'],
    queryFn: ({ signal }) => readAll((page, pageSignal) =>
      api.listGymCardProducts({ page, pageSize: 100 }, pageSignal ?? signal)),
    staleTime: 30_000,
    retry: false,
  })
  const packagesQuery = useQuery({
    queryKey: ['products', owner, 'lesson-package', 'directory'],
    queryFn: ({ signal }) => readAll((page, pageSignal) =>
      api.listLessonPackageProducts({ page, pageSize: 100 }, pageSignal ?? signal)),
    staleTime: 30_000,
    retry: false,
  })

  const products = computed(() => {
    const map = new Map<EntityId, DirectoryEntry>()
    for (const view of cardsQuery.data.value ?? []) map.set(view.id, view)
    for (const view of packagesQuery.data.value ?? []) map.set(view.id, view)
    return map
  })
  const failed = computed(() => cardsQuery.isError.value || packagesQuery.isError.value)
  return { products, failed }
}

/** 激活策略的页面文案：立即生效 / 顺序接续。 */
export function giftPolicyLabel(policy: GiftActivationPolicy): string {
  return policy === 'immediate' ? '立即生效' : '顺序接续'
}

/** 奖励条款摘要：「N 张 · 立即生效」；列表奖励列与冲突面板共用这一份。 */
export function giftTermsText(terms: { rewardQuantity: number; activationPolicy: GiftActivationPolicy }): string {
  return `${terms.rewardQuantity} 张 · ${giftPolicyLabel(terms.activationPolicy)}`
}
