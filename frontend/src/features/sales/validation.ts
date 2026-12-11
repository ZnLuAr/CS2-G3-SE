import { isEntityId } from '../../shared/api/types'
import type {
  GiftGrant, GymCard, GymCardSaleInput, GymCardSaleResult, LessonPackage, LessonPackageSaleInput,
  LessonPackageSaleResult, SaleItem, SaleOrder, SalePayment,
} from './types'

const METHODS = ['cash', 'card', 'transfer'] as const
const KINDS = ['gym_card', 'lesson_package'] as const
const CARD_STATUSES = ['active', 'void'] as const
const PACKAGE_STATUSES = ['active', 'void'] as const
const START_POLICIES = ['immediate', 'append'] as const

function isString(value: unknown): value is string {
  return typeof value === 'string'
}

/** 金额是两位小数的字符串；这里只按合同校验是非空字符串，格式由服务端保证。 */
function isAmount(value: unknown): value is string {
  return isString(value) && value.length > 0
}

function oneOf<T extends string>(values: readonly T[], value: unknown): value is T {
  return isString(value) && (values as readonly string[]).includes(value)
}

function isId(value: unknown): value is string {
  return isEntityId(value)
}

/** 非空名称。 */
function isName(value: unknown): value is string {
  return isString(value) && value.length > 0
}

/** 计数字段：课节、次数是正整数，剩余与占用是非负整数。 */
function isCount(value: unknown, minimum: number): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= minimum
}

/**
 * 判断待核实记录里的售卡输入是不是合同形状：会员与产品编号、付款方式枚举，且没有多余键
 * （冻结记录的载荷键序不能改，多一个键就不再是被核实的同一笔提交）。
 */
export function isGymCardSaleInput(value: unknown): value is GymCardSaleInput {
  if (!value || typeof value !== 'object') return false
  const keys = Object.keys(value)
  return keys.length === 3 && keys.every(key => key === 'memberId' || key === 'gymCardProductId' || key === 'method')
    && isId((value as Record<string, unknown>).memberId)
    && isId((value as Record<string, unknown>).gymCardProductId)
    && oneOf(METHODS, (value as Record<string, unknown>).method)
}

/** 同上，售课包输入。 */
export function isLessonPackageSaleInput(value: unknown): value is LessonPackageSaleInput {
  if (!value || typeof value !== 'object') return false
  const keys = Object.keys(value)
  return keys.length === 3 && keys.every(key => key === 'memberId' || key === 'lessonPackageProductId' || key === 'method')
    && isId((value as Record<string, unknown>).memberId)
    && isId((value as Record<string, unknown>).lessonPackageProductId)
    && oneOf(METHODS, (value as Record<string, unknown>).method)
}

function isSaleOrderShape(value: unknown): value is SaleOrder {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isId(view.id) && isId(view.memberId) && oneOf(KINDS, view.kind)
    && isAmount(view.totalAmount) && isString(view.soldAt) && isId(view.operatorId)
}

function isSaleItemShape(value: unknown): value is SaleItem {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isId(view.id) && isId(view.saleOrderId) && oneOf(KINDS, view.kind)
    && isId(view.productId) && isName(view.productName) && isCount(view.quantity, 1)
    && isAmount(view.unitPrice) && isAmount(view.lineAmount)
}

function isSalePaymentShape(value: unknown): value is SalePayment {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isId(view.id) && isId(view.saleOrderId) && isId(view.memberId)
    && isAmount(view.amount) && oneOf(METHODS, view.method) && isString(view.paidAt) && isId(view.operatorId)
}

function isGymCardOriginShape(value: unknown): value is GymCard['origin'] {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  if (view.originKind === 'purchase') {
    return isId(view.saleOrderId) && isId(view.saleItemId)
  }
  if (view.originKind === 'gift') {
    return isId(view.giftGrantId) && isId(view.triggerSaleOrderId) && isId(view.triggerSaleItemId) && isId(view.giftRuleId)
  }
  return false
}

function isGymCardShape(value: unknown): value is GymCard {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  const common = isId(view.id) && isId(view.memberId) && isId(view.productId) && isName(view.name)
    && isGymCardOriginShape(view.origin) && oneOf(CARD_STATUSES, view.status)
    && isString(view.createdAt) && isString(view.updatedAt)
  if (view.kind === 'duration') {
    return common && isCount(view.validDays, 1) && oneOf(START_POLICIES, view.startPolicy)
      && isString(view.validFrom) && isString(view.validUntil)
  }
  if (view.kind === 'visit') {
    return common && isCount(view.totalEntries, 1) && isCount(view.remainingEntries, 0)
  }
  return false
}

function isLessonPackageShape(value: unknown): value is LessonPackage {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isId(view.id) && isId(view.memberId) && isId(view.productId) && isId(view.saleOrderId) && isId(view.saleItemId)
    && isName(view.name) && isCount(view.totalLessons, 1) && isCount(view.remainingLessons, 0) && isCount(view.reservedLessons, 0)
    && isString(view.validFrom) && (view.validUntil === null || isString(view.validUntil))
    && oneOf(PACKAGE_STATUSES, view.status) && isString(view.createdAt) && isString(view.updatedAt)
}

function isGiftGrantShape(value: unknown): value is GiftGrant {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isId(view.id) && isId(view.memberId) && isId(view.triggerSaleOrderId) && isId(view.triggerSaleItemId)
    && isId(view.giftRuleId) && isCount(view.sequence, 1) && isId(view.gymCardId) && isString(view.grantedAt)
}

/**
 * 判断 2xx 响应体是不是合同形状的售卡结果：提交与核实的调用方在进成功态前先过这一关，
 * 空响应体或形状不对的提交按结果未知处理，核实的按损坏记录处理。
 */
export function isGymCardSaleResult(value: unknown): value is GymCardSaleResult {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isSaleOrderShape(view.order) && isSaleItemShape(view.item)
    && isSalePaymentShape(view.payment) && isGymCardShape(view.card)
}

/** 同上，售课包结果：课包、赠送记录与逐张赠卡都要过形状。 */
export function isLessonPackageSaleResult(value: unknown): value is LessonPackageSaleResult {
  if (!value || typeof value !== 'object') return false
  const view = value as Record<string, unknown>
  return isSaleOrderShape(view.order) && isSaleItemShape(view.item) && isSalePaymentShape(view.payment)
    && isLessonPackageShape(view.package) && Array.isArray(view.giftGrants) && view.giftGrants.every(isGiftGrantShape)
    && Array.isArray(view.giftedCards) && view.giftedCards.every(isGymCardShape)
}
