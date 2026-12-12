import { isEntityId, type EntityId } from '../../../shared/api/types'
import type { GiftActivationPolicy, GiftRuleRevisionInput, GiftRuleView } from './api'

/** 合同 12.2.4 奖励数量的上限；页面输入按同一上限拦截。 */
export const GIFT_QUANTITY_MAX = 2147483647

/** 表单字段的行内错误文案；键与后端 422 fields 的字段名一致。 */
export interface GiftRuleFormErrors {
  triggerProductId?: string
  rewardGymCardProductId?: string
  rewardQuantity?: string
  activationPolicy?: string
}

/** 奖励条款的草稿：产品编号在未选择时为 null，数量保留输入原样便于回显。 */
export interface GiftRuleDraft {
  rewardGymCardProductId: EntityId | null
  rewardQuantity: string
  activationPolicy: GiftActivationPolicy
}

/** 把数量的输入文本转成正整数；空、非整数、越界都返回 null。 */
export function checkGiftQuantity(raw: string): number | null {
  const value = raw.trim()
  if (!/^[1-9][0-9]*$/.test(value)) return null
  const parsed = Number(value)
  return Number.isSafeInteger(parsed) && parsed >= 1 && parsed <= GIFT_QUANTITY_MAX ? parsed : null
}

/**
 * 校验奖励条款草稿：产品未选、数量不是 1 以上的整数时返回 null 与行内错误。
 * immediate 策略的数量固定为 1 由页面在切换策略时自动改写，这里不再报错。
 */
export function normalizeGiftTerms(draft: GiftRuleDraft): {
  terms: GiftRuleRevisionInput | null
  errors: GiftRuleFormErrors
} {
  const errors: GiftRuleFormErrors = {}
  const productId = draft.rewardGymCardProductId
  if (productId === null) errors.rewardGymCardProductId = '请选择奖励期限卡产品。'
  const quantity = checkGiftQuantity(draft.rewardQuantity)
  if (quantity === null) errors.rewardQuantity = '奖励数量必须是 1 以上的整数。'
  if (productId === null || quantity === null) return { terms: null, errors }
  return {
    terms: {
      rewardGymCardProductId: productId,
      rewardQuantity: quantity,
      activationPolicy: draft.activationPolicy,
    },
    errors,
  }
}

/** 奖励条款是否与规则视图一致；替换页按它判断「没有改动」并提示。 */
export function sameGiftTerms(terms: GiftRuleRevisionInput, view: GiftRuleView): boolean {
  return terms.rewardGymCardProductId === view.rewardGymCardProductId
    && terms.rewardQuantity === view.rewardQuantity
    && terms.activationPolicy === view.activationPolicy
}
