import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia } from 'pinia'
import { pendingSpecs } from '../../src/app/pendingOperations'
import {
  createPendingCommandsStore, pendingKey, type PendingCommand,
} from '../../src/shared/pendingCommands'
import { isGymCardSaleInput, isGymCardSaleResult, isLessonPackageSaleInput, isLessonPackageSaleResult } from '../../src/features/sales/validation'

// 销售待核实登记（售卡与售课包）：横幅文字、处理页路径、输入校验与记录存取往返。
const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
const CARD_INPUT = { memberId: '12', gymCardProductId: '11', method: 'cash' } as const
const PACKAGE_INPUT = { memberId: '12', lessonPackageProductId: '21', method: 'transfer' } as const
const CARD_RECORD: PendingCommand = {
  requestId: REQUEST_ID, operation: 'sell_gym_card', input: { ...CARD_INPUT }, savedAt: '2026-12-10T06:32:00.000Z',
}
const PACKAGE_RECORD: PendingCommand = {
  requestId: REQUEST_ID, operation: 'sell_lesson_package', input: { ...PACKAGE_INPUT }, savedAt: '2026-12-10T06:40:00.000Z',
}

const SOLD_AT = '2026-12-01T02:30:00Z'
const ORDER = { id: '301', memberId: '12', kind: 'gym_card', totalAmount: '1280.00', soldAt: SOLD_AT, operatorId: '3' } as const
const ITEM = { id: '351', saleOrderId: '301', kind: 'gym_card', productId: '11', productName: '单月健身卡', quantity: 1, unitPrice: '1280.00', lineAmount: '1280.00' } as const
const PAYMENT = { id: '401', saleOrderId: '301', memberId: '12', amount: '1280.00', method: 'cash', paidAt: SOLD_AT, operatorId: '3' } as const
const DURATION_CARD = {
  kind: 'duration', id: '501', memberId: '12', productId: '11', name: '单月健身卡', validDays: 30, startPolicy: 'append',
  validFrom: '2026-12-15', validUntil: '2027-01-14', status: 'active',
  origin: { originKind: 'purchase', saleOrderId: '301', saleItemId: '351' }, createdAt: SOLD_AT, updatedAt: SOLD_AT,
} as const

beforeEach(() => sessionStorage.clear())

describe('销售待核实的横幅登记', () => {
  it('两个操作名的文字、描述与处理页路径', () => {
    expect(pendingSpecs.sell_gym_card.label).toBe('售卡结果待核实')
    expect(pendingSpecs.sell_gym_card.describe({ ...CARD_INPUT })).toBe('会员 12 的健身房卡')
    expect(pendingSpecs.sell_gym_card.path).toBe('/front/sales')
    expect(pendingSpecs.sell_lesson_package.label).toBe('售课包结果待核实')
    expect(pendingSpecs.sell_lesson_package.describe({ ...PACKAGE_INPUT })).toBe('会员 12 的私教课包')
    expect(pendingSpecs.sell_lesson_package.path).toBe('/front/sales')
  })

  it('输入校验只放行合同形状：编号、付款方式枚举与无多余键', () => {
    expect(isGymCardSaleInput({ ...CARD_INPUT })).toBe(true)
    expect(isGymCardSaleInput({ ...CARD_INPUT, method: 'card' })).toBe(true)
    expect(isLessonPackageSaleInput({ ...PACKAGE_INPUT })).toBe(true)
    // 编号非法、付款方式不在枚举内、多余或缺失键、非对象都不放行。
    expect(isGymCardSaleInput({ ...CARD_INPUT, memberId: '012' })).toBe(false)
    expect(isGymCardSaleInput({ ...CARD_INPUT, gymCardProductId: 'x' })).toBe(false)
    expect(isGymCardSaleInput({ ...CARD_INPUT, method: 'wechat' })).toBe(false)
    expect(isGymCardSaleInput({ ...CARD_INPUT, amount: '1280.00' })).toBe(false)
    expect(isGymCardSaleInput({ memberId: '12', gymCardProductId: '11' })).toBe(false)
    expect(isGymCardSaleInput(null)).toBe(false)
    expect(isLessonPackageSaleInput({ ...PACKAGE_INPUT, lessonPackageProductId: '' })).toBe(false)
    expect(isLessonPackageSaleInput({ ...PACKAGE_INPUT, extra: 1 })).toBe(false)
    // 两类输入互不放行：产品键名不同。
    expect(isGymCardSaleInput({ ...PACKAGE_INPUT })).toBe(false)
    expect(isLessonPackageSaleInput({ ...CARD_INPUT })).toBe(false)
  })

  it('待核实记录存取两种销售记录的往返：保存后能按账号读回，清除后不再列出', () => {
    const store = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
    store.save('3', CARD_RECORD)
    store.save('3', PACKAGE_RECORD)
    // 记录同步写进存储，键里带操作名与请求编号。
    expect(Object.keys(sessionStorage).sort()).toEqual([
      `gym.pending.3.sell_gym_card.${REQUEST_ID}`,
      `gym.pending.3.sell_lesson_package.${REQUEST_ID}`,
    ])
    expect(store.listFor('3')).toEqual([CARD_RECORD, PACKAGE_RECORD])
    expect(store.listFor('4')).toEqual([])

    store.remove('3', PACKAGE_RECORD)
    expect(store.listFor('3')).toEqual([CARD_RECORD])
    expect(Object.keys(sessionStorage)).toEqual([`gym.pending.3.sell_gym_card.${REQUEST_ID}`])
  })

  it('刷新后从存储读回两种销售记录，损坏的输入被忽略', () => {
    sessionStorage.setItem(pendingKey('3', CARD_RECORD), JSON.stringify(CARD_RECORD))
    sessionStorage.setItem(pendingKey('3', PACKAGE_RECORD), JSON.stringify({ ...PACKAGE_RECORD, input: { ...PACKAGE_INPUT, method: 'alipay' } }))
    const store = createPendingCommandsStore({ storage: sessionStorage, specs: pendingSpecs })(createPinia())
    expect(store.listFor('3')).toEqual([CARD_RECORD])
  })
})

describe('销售结果的形状守卫', () => {
  it('售卡结果：合法形状放行，缺字段、坏编号与非法卡形状不放行', () => {
    const result = { order: ORDER, item: ITEM, payment: PAYMENT, card: DURATION_CARD }
    expect(isGymCardSaleResult(result)).toBe(true)
    expect(isGymCardSaleResult({ ...result, card: { ...DURATION_CARD, validFrom: 42 } })).toBe(false)
    expect(isGymCardSaleResult({ order: ORDER, item: ITEM, payment: PAYMENT })).toBe(false)
    expect(isGymCardSaleResult({ ...result, order: { ...ORDER, totalAmount: null } })).toBe(false)
    expect(isGymCardSaleResult({ ...result, payment: { ...PAYMENT, method: 'wechat' } })).toBe(false)
    // 次卡形状也放行：总次数与剩余次数是整数，来源只有购买形。
    expect(isGymCardSaleResult({
      ...result,
      card: {
        kind: 'visit', id: '501', memberId: '12', productId: '11', name: '十次入场卡', totalEntries: 10, remainingEntries: 10,
        status: 'active', origin: { originKind: 'purchase', saleOrderId: '301', saleItemId: '351' }, createdAt: SOLD_AT, updatedAt: SOLD_AT,
      },
    })).toBe(true)
  })

  it('售课包结果：课包、赠送记录与逐张赠卡都过形状；null 有效期放行，坏赠卡不放行', () => {
    const PACKAGE = {
      id: '801', memberId: '12', productId: '21', saleOrderId: '301', saleItemId: '351', name: '体态改善 10 节私教课包',
      totalLessons: 10, remainingLessons: 10, reservedLessons: 0, validFrom: '2026-12-15', validUntil: null, status: 'active',
      createdAt: SOLD_AT, updatedAt: SOLD_AT,
    }
    const GRANT = { id: '601', memberId: '12', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71', sequence: 1, gymCardId: '502', grantedAt: SOLD_AT }
    const GIFT_CARD = {
      kind: 'duration', id: '502', memberId: '12', productId: '12', name: '单月健身卡', validDays: 30, startPolicy: 'immediate',
      validFrom: '2026-12-15', validUntil: '2027-01-14', status: 'active',
      origin: { originKind: 'gift', giftGrantId: '601', triggerSaleOrderId: '301', triggerSaleItemId: '351', giftRuleId: '71' },
      createdAt: SOLD_AT, updatedAt: SOLD_AT,
    }
    const result = {
      order: { ...ORDER, kind: 'lesson_package' }, item: { ...ITEM, kind: 'lesson_package' }, payment: PAYMENT,
      package: PACKAGE, giftGrants: [GRANT], giftedCards: [GIFT_CARD],
    }
    expect(isLessonPackageSaleResult(result)).toBe(true)
    expect(isLessonPackageSaleResult({ ...result, package: { ...PACKAGE, validUntil: 42 } })).toBe(false)
    expect(isLessonPackageSaleResult({ ...result, giftGrants: [{ ...GRANT, sequence: 0 }] })).toBe(false)
    expect(isLessonPackageSaleResult({ ...result, giftedCards: [{ ...GIFT_CARD, origin: { originKind: 'other' } }] })).toBe(false)
    expect(isLessonPackageSaleResult({ ...result, giftedCards: '两张' })).toBe(false)
    // 售卡结果不是售课包结果：没有 package 键。
    expect(isLessonPackageSaleResult({ order: ORDER, item: ITEM, payment: PAYMENT, card: DURATION_CARD })).toBe(false)
  })
})
