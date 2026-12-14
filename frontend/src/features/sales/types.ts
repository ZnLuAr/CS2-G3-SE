import type { EntityId } from '../../shared/api/types'

/** 销售订单的种类：健身房卡或私教课包。 */
export type OrderKind = 'gym_card' | 'lesson_package'

/** 收款方式：现金、刷卡、转账。 */
export type PaymentMethod = 'cash' | 'card' | 'transfer'

/** 健身房卡状态：有效或已作废。 */
export type GymCardStatus = 'active' | 'void'

/** 私教课包状态：有效或已作废。 */
export type LessonPackageStatus = 'active' | 'void'

/** 期限卡的生效策略：立即生效，或并入会员现有有效期。 */
export type GymCardStartPolicy = 'immediate' | 'append'

/** 合同 `SaleOrderView` 的 HTTP 表示：只有会员与操作者的编号，页面不另发请求拼姓名。 */
export interface SaleOrder {
  id: EntityId
  memberId: EntityId
  kind: OrderKind
  /** 两位小数金额字符串。 */
  totalAmount: string
  /** UTC ISO 字符串，按浏览器时区显示。 */
  soldAt: string
  operatorId: EntityId
}

/** 合同 `SaleItemView` 的 HTTP 表示：订单里的一行销售项目。 */
export interface SaleItem {
  id: EntityId
  saleOrderId: EntityId
  kind: OrderKind
  productId: EntityId
  productName: string
  quantity: number
  /** 两位小数金额字符串。 */
  unitPrice: string
  lineAmount: string
}

/** 合同 `SalePaymentView` 的 HTTP 表示：本订单的那一笔付款。 */
export interface SalePayment {
  id: EntityId
  saleOrderId: EntityId
  memberId: EntityId
  /** 两位小数金额字符串。 */
  amount: string
  method: PaymentMethod
  paidAt: string
  operatorId: EntityId
}

/** 卡的来源：购买形来自本订单的销售项；赠送形来自赠卡发放记录，带触发本单的订单与销售项编号。 */
export interface PurchasedGymCardOrigin {
  originKind: 'purchase'
  saleOrderId: EntityId
  saleItemId: EntityId
}

export interface GiftedGymCardOrigin {
  originKind: 'gift'
  giftGrantId: EntityId
  triggerSaleOrderId: EntityId
  triggerSaleItemId: EntityId
  giftRuleId: EntityId
}

export type GymCardOrigin = PurchasedGymCardOrigin | GiftedGymCardOrigin

/** 期限卡：`validFrom`～`validUntil` 是服务端算出的实际生效期，原样显示不自行推算。 */
export interface DurationGymCard {
  kind: 'duration'
  id: EntityId
  memberId: EntityId
  productId: EntityId
  name: string
  origin: GymCardOrigin
  status: GymCardStatus
  validDays: number
  startPolicy: GymCardStartPolicy
  /** `YYYY-MM-DD`，原样显示。 */
  validFrom: string
  validUntil: string
  createdAt: string
  updatedAt: string
}

/** 次卡：总次数与剩余次数由服务端维护；来源只有购买形，赠送只出现在期限卡上。 */
export interface VisitGymCard {
  kind: 'visit'
  id: EntityId
  memberId: EntityId
  productId: EntityId
  name: string
  origin: PurchasedGymCardOrigin
  status: GymCardStatus
  totalEntries: number
  remainingEntries: number
  createdAt: string
  updatedAt: string
}

export type GymCard = DurationGymCard | VisitGymCard

/** 私教课包：有效期不设时 `validUntil` 为 null，页面显示「长期」。 */
export interface LessonPackage {
  id: EntityId
  memberId: EntityId
  productId: EntityId
  saleOrderId: EntityId
  saleItemId: EntityId
  name: string
  totalLessons: number
  remainingLessons: number
  reservedLessons: number
  /** `YYYY-MM-DD`，原样显示。 */
  validFrom: string
  validUntil: string | null
  status: LessonPackageStatus
  createdAt: string
  updatedAt: string
}

/** 赠卡发放记录：`gymCardId` 对应详情响应 `gymCards` 里按赠送产生的卡。 */
export interface GiftGrant {
  id: EntityId
  memberId: EntityId
  triggerSaleOrderId: EntityId
  triggerSaleItemId: EntityId
  giftRuleId: EntityId
  /** 本单发放的赠卡序号，从 1 起。 */
  sequence: number
  gymCardId: EntityId
  grantedAt: string
}

/** 合同 `SaleOrderDetailView` 的 HTTP 表示：订单、销售项目、付款与产生的权益。 */
export interface SaleOrderDetail {
  order: SaleOrder
  items: SaleItem[]
  payment: SalePayment
  gymCards: GymCard[]
  lessonPackages: LessonPackage[]
  giftGrants: GiftGrant[]
}

/** 售卡命令的冻结输入（待核实记录里存的载荷）：金额与生效期只在服务端计算，这里不携带。 */
export interface GymCardSaleInput {
  memberId: EntityId
  gymCardProductId: EntityId
  method: PaymentMethod
}

/** 售课包命令的冻结输入：同售卡，只带会员、产品与付款方式。 */
export interface LessonPackageSaleInput {
  memberId: EntityId
  lessonPackageProductId: EntityId
  method: PaymentMethod
}

/** 合同 `GymCardSaleResultView` 的 HTTP 表示：售卡的订单、项目、付款与所办的卡。 */
export interface GymCardSaleResult {
  order: SaleOrder
  item: SaleItem
  payment: SalePayment
  card: GymCard
}

/** 合同 `LessonPackageSaleResultView` 的 HTTP 表示：售课包的结果附赠送记录与赠卡。 */
export interface LessonPackageSaleResult {
  order: SaleOrder
  item: SaleItem
  payment: SalePayment
  package: LessonPackage
  giftGrants: GiftGrant[]
  giftedCards: GymCard[]
}

/** 候选的期限卡产品：办理页单选列表的条目之一，条款摘要用天数与生效策略。 */
export interface DurationGymCardProduct {
  kind: 'duration'
  id: EntityId
  name: string
  price: string
  validDays: number
  startPolicy: GymCardStartPolicy
  isSaleEnabled: boolean
  isGiftEnabled: boolean
  createdAt: string
  updatedAt: string
}

/** 候选的次卡产品：没有生效策略与赠送状态。 */
export interface VisitGymCardProduct {
  kind: 'visit'
  id: EntityId
  name: string
  price: string
  totalEntries: number
  isSaleEnabled: boolean
  createdAt: string
  updatedAt: string
}

/** 按 kind 收窄的健身房卡产品候选。 */
export type GymCardProduct = DurationGymCardProduct | VisitGymCardProduct

/** 候选的私教课包产品：有效期不设时 `validDays` 为 null，列表显示「长期」。 */
export interface LessonPackageProduct {
  id: EntityId
  name: string
  price: string
  lessonCredits: number
  validDays: number | null
  isSaleEnabled: boolean
  createdAt: string
  updatedAt: string
}

/** 订单种类、付款方式与生效策略的显示文字：办理页、待核实面板与结果面板共用同一份。 */
export const KIND_LABELS: Record<OrderKind, string> = { gym_card: '健身房卡', lesson_package: '私教课包' }
export const METHOD_LABELS: Record<PaymentMethod, string> = { cash: '现金', card: '刷卡', transfer: '转账' }
export const POLICY_LABELS: Record<GymCardStartPolicy, string> = { immediate: '立即生效', append: '并入现有有效期' }
