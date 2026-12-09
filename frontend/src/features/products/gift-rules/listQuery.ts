import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId, type EntityId } from '../../../shared/api/types'
import type { GiftRuleListParams } from './api'
import { PAGE_SIZES } from '../listQuery'

export const GIFT_RULES_PATH = '/admin/gift-rules'
export const GIFT_RULES_NEW_PATH = '/admin/gift-rules/new'

/**
 * 列表页的筛选与分页状态，与地址栏查询参数一一对应。两个产品编号是字符串：
 * 空串表示不按该产品筛选，非空时一定通过编号校验。
 */
export interface GiftRuleListState {
  page: number
  pageSize: number
  triggerProductId: string
  rewardGymCardProductId: string
  /** undefined 表示不按启用状态筛选。 */
  isActive: boolean | undefined
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的筛选与分页；无效值回落到默认值，不报错。 */
export function parseGiftRuleListQuery(query: LocationQuery): GiftRuleListState {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const isActive = text(query, 'isActive')
  const trigger = text(query, 'triggerProductId').trim()
  const reward = text(query, 'rewardGymCardProductId').trim()
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    triggerProductId: isEntityId(trigger) ? trigger : '',
    rewardGymCardProductId: isEntityId(reward) ? reward : '',
    isActive: isActive === 'true' ? true : isActive === 'false' ? false : undefined,
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数。 */
export function toGiftRuleLocationQuery(state: GiftRuleListState): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (state.page !== 1) result.page = String(state.page)
  if (state.pageSize !== 20) result.pageSize = String(state.pageSize)
  if (state.triggerProductId) result.triggerProductId = state.triggerProductId
  if (state.rewardGymCardProductId) result.rewardGymCardProductId = state.rewardGymCardProductId
  if (state.isActive !== undefined) result.isActive = state.isActive ? 'true' : 'false'
  return result
}

/** 是否带着筛选条件：空库与「查询无结果」按它区分文案。 */
export function hasGiftRuleFilters(state: GiftRuleListState): boolean {
  return Boolean(state.triggerProductId) || Boolean(state.rewardGymCardProductId) || state.isActive !== undefined
}

/** 转为列表接口参数：空筛选项不发送。 */
export function toGiftRuleListParams(state: GiftRuleListState): GiftRuleListParams {
  return {
    page: state.page,
    pageSize: state.pageSize,
    triggerProductId: state.triggerProductId || undefined,
    rewardGymCardProductId: state.rewardGymCardProductId || undefined,
    isActive: state.isActive,
  }
}

/** 详情与替换路径；链接一律经这两个助手生成。 */
export function giftRuleDetailPath(ruleId: EntityId): string {
  return `${GIFT_RULES_PATH}/${ruleId}`
}

export function giftRuleReplacePath(ruleId: EntityId): string {
  return `${giftRuleDetailPath(ruleId)}/replace`
}
