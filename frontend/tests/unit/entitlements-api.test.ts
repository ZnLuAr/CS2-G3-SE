import { describe, expect, it } from 'vitest'
import {
  isGymCardPage, isGymCardView, isGymMembershipView, isLessonPackagePage, isLessonPackageView,
} from '../../src/features/products/entitlements/api'
import type { DurationGymCardView, LessonPackageView, VisitGymCardView } from '../../src/features/products/entitlements/api'

const STAMP = '2026-11-01T02:00:00Z'

const PURCHASE = { originKind: 'purchase', saleOrderId: '88', saleItemId: '101' } as const
const GIFT = { originKind: 'gift', giftGrantId: '15', triggerSaleOrderId: '88', triggerSaleItemId: '102', giftRuleId: '3' } as const

function durationCard(overrides: Partial<DurationGymCardView> = {}): DurationGymCardView {
  return {
    kind: 'duration',
    id: '31', memberId: '12', productId: '5', name: '标准年卡',
    validDays: 365, startPolicy: 'immediate',
    validFrom: '2026-11-01', validUntil: '2027-10-31',
    status: 'active', origin: PURCHASE, createdAt: STAMP, updatedAt: STAMP,
    ...overrides,
  }
}

function visitCard(overrides: Partial<VisitGymCardView> = {}): VisitGymCardView {
  return {
    kind: 'visit',
    id: '32', memberId: '12', productId: '6', name: '30 次卡',
    totalEntries: 30, remainingEntries: 27,
    status: 'active', origin: PURCHASE, createdAt: STAMP, updatedAt: STAMP,
    ...overrides,
  }
}

function pkg(overrides: Partial<LessonPackageView> = {}): LessonPackageView {
  return {
    id: '41', memberId: '12', productId: '7', saleOrderId: '91', saleItemId: '104',
    name: '私教 10 节', totalLessons: 10, remainingLessons: 8, reservedLessons: 2, availableLessons: 6,
    validFrom: '2026-11-01', validUntil: null, status: 'active',
    createdAt: STAMP, updatedAt: STAMP,
    ...overrides,
  }
}

describe('权益响应形状守卫', () => {
  it('期限卡两个来源形都通过，次卡只接受购买来源', () => {
    expect(isGymCardView(durationCard())).toBe(true)
    expect(isGymCardView(durationCard({ origin: GIFT, name: '赠送月卡' }))).toBe(true)
    expect(isGymCardView(visitCard())).toBe(true)
    // 次卡的来源只有购买（没有赠送次卡），赠送形判为形状不对。
    expect(isGymCardView(visitCard({ origin: GIFT as unknown as VisitGymCardView['origin'] }))).toBe(false)
  })

  it('判别键缺失、未知或字段形状不对时不通过', () => {
    expect(isGymCardView(null)).toBe(false)
    expect(isGymCardView({})).toBe(false)
    expect(isGymCardView({ ...durationCard(), kind: 'voucher' })).toBe(false)
    // 编号必须是业务编号字符串，日期必须是纯日期。
    expect(isGymCardView(durationCard({ id: '031' }))).toBe(false)
    expect(isGymCardView(durationCard({ validFrom: '2026-11-01T00:00:00Z' }))).toBe(false)
    expect(isGymCardView(durationCard({ validDays: '365' as unknown as number }))).toBe(false)
    expect(isGymCardView(durationCard({ startPolicy: 'deferred' as unknown as DurationGymCardView['startPolicy'] }))).toBe(false)
    expect(isGymCardView(visitCard({ remainingEntries: Number.NaN }))).toBe(false)
    // 来源联合缺判别键或编号非法时不通过。
    expect(isGymCardView(durationCard({ origin: { saleOrderId: '88', saleItemId: '101' } as unknown as DurationGymCardView['origin'] }))).toBe(false)
    expect(isGymCardView(durationCard({ origin: { originKind: 'purchase', saleOrderId: 'a', saleItemId: '101' } as unknown as DurationGymCardView['origin'] }))).toBe(false)
  })

  it('课包的截止日期两形都通过，非法值不通过', () => {
    expect(isLessonPackageView(pkg())).toBe(true)
    expect(isLessonPackageView(pkg({ validUntil: '2027-05-01' }))).toBe(true)
    expect(isLessonPackageView(pkg({ validUntil: '' }))).toBe(false)
    expect(isLessonPackageView(pkg({ availableLessons: '6' as unknown as number }))).toBe(false)
    expect(isLessonPackageView(pkg({ saleOrderId: 91 as unknown as LessonPackageView['saleOrderId'] }))).toBe(false)
  })

  it('资格视图校验业务日期与编号字符串数组', () => {
    expect(isGymMembershipView({ memberId: '12', businessDate: '2026-12-09', isMember: true, eligibleCardIds: ['31', '32'] })).toBe(true)
    expect(isGymMembershipView({ memberId: '12', businessDate: '2026-12-09', isMember: false, eligibleCardIds: [] })).toBe(true)
    expect(isGymMembershipView({ memberId: '012', businessDate: '2026-12-09', isMember: true, eligibleCardIds: [] })).toBe(false)
    expect(isGymMembershipView({ memberId: '12', businessDate: '2026-12-09T00:00:00Z', isMember: true, eligibleCardIds: [] })).toBe(false)
    expect(isGymMembershipView({ memberId: '12', businessDate: '2026-12-09', isMember: 1, eligibleCardIds: [] })).toBe(false)
    expect(isGymMembershipView({ memberId: '12', businessDate: '2026-12-09', isMember: true, eligibleCardIds: [31] })).toBe(false)
  })

  it('分页守卫逐项校验元素并校验分页元数据', () => {
    expect(isGymCardPage({ items: [durationCard(), visitCard()], total: 2, page: 1, pageSize: 20 })).toBe(true)
    expect(isGymCardPage({ items: [durationCard(), { id: '32' }], total: 2, page: 1, pageSize: 20 })).toBe(false)
    expect(isGymCardPage({ items: [], total: 0, page: 0, pageSize: 20 })).toBe(false)
    expect(isGymCardPage({ items: [], total: -1, page: 1, pageSize: 20 })).toBe(false)
    expect(isGymCardPage({ items: [], total: 0, page: 1 })).toBe(false)
    expect(isLessonPackagePage({ items: [pkg()], total: 1, page: 1, pageSize: 20 })).toBe(true)
    expect(isLessonPackagePage({ items: [pkg({ status: 'void' })], total: 1, page: 1, pageSize: 20 })).toBe(true)
    expect(isLessonPackagePage({ items: null, total: 1, page: 1, pageSize: 20 })).toBe(false)
  })
})
