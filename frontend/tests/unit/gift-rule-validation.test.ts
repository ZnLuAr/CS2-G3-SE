import { describe, expect, it } from 'vitest'
import { checkGiftQuantity, normalizeGiftTerms, sameGiftTerms, type GiftRuleDraft } from '../../src/features/products/gift-rules/validation'

const TS = '2026-12-01T02:00:00Z'
const TERMS = { rewardGymCardProductId: '12', rewardQuantity: 2, activationPolicy: 'append' as const }

function draft(overrides: Partial<GiftRuleDraft> = {}): GiftRuleDraft {
  return { rewardGymCardProductId: '12', rewardQuantity: '2', activationPolicy: 'append', ...overrides }
}

describe('赠卡规则条款的输入校验', () => {
  it('checkGiftQuantity：1 以上的整数通过；空、零、前导零、小数、越界与溢出都拒绝', () => {
    expect(checkGiftQuantity('1')).toBe(1)
    expect(checkGiftQuantity('2147483647')).toBe(2147483647)
    expect(checkGiftQuantity(' 3 ')).toBe(3)
    expect(checkGiftQuantity('')).toBeNull()
    expect(checkGiftQuantity('0')).toBeNull()
    expect(checkGiftQuantity('03')).toBeNull()
    expect(checkGiftQuantity('1.5')).toBeNull()
    expect(checkGiftQuantity('-1')).toBeNull()
    expect(checkGiftQuantity('abc')).toBeNull()
    expect(checkGiftQuantity('2147483648')).toBeNull()
    expect(checkGiftQuantity('99999999999999999999')).toBeNull()
  })

  it('normalizeGiftTerms：产品未选或数量不合法时不产出条款，错误落在对应字段', () => {
    expect(normalizeGiftTerms(draft({ rewardGymCardProductId: null }))).toEqual({
      terms: null,
      errors: { rewardGymCardProductId: '请选择奖励期限卡产品。' },
    })
    expect(normalizeGiftTerms(draft({ rewardQuantity: '' }))).toEqual({
      terms: null,
      errors: { rewardQuantity: '奖励数量必须是 1 以上的整数。' },
    })
    const both = normalizeGiftTerms(draft({ rewardGymCardProductId: null, rewardQuantity: 'x' }))
    expect(both.terms).toBeNull()
    expect(both.errors.rewardGymCardProductId).toBeDefined()
    expect(both.errors.rewardQuantity).toBeDefined()
  })

  it('normalizeGiftTerms：草稿合法时产出条款输入（数量取数值）', () => {
    expect(normalizeGiftTerms(draft({ rewardQuantity: ' 3 ' }))).toEqual({
      terms: { rewardGymCardProductId: '12', rewardQuantity: 3, activationPolicy: 'append' },
      errors: {},
    })
  })

  it('sameGiftTerms：三个字段逐一比对，任何一个不同都不算一致', () => {
    expect(sameGiftTerms(TERMS, {
      id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
      rewardQuantity: 2, activationPolicy: 'append', version: 2, isActive: true,
      createdAt: TS, updatedAt: TS,
    })).toBe(true)
    expect(sameGiftTerms({ ...TERMS, rewardQuantity: 3 }, {
      id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
      rewardQuantity: 2, activationPolicy: 'append', version: 2, isActive: true,
      createdAt: TS, updatedAt: TS,
    })).toBe(false)
    expect(sameGiftTerms({ ...TERMS, activationPolicy: 'immediate' as const }, {
      id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
      rewardQuantity: 2, activationPolicy: 'append', version: 2, isActive: true,
      createdAt: TS, updatedAt: TS,
    })).toBe(false)
    expect(sameGiftTerms({ ...TERMS, rewardGymCardProductId: '13' }, {
      id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
      rewardQuantity: 2, activationPolicy: 'append', version: 2, isActive: true,
      createdAt: TS, updatedAt: TS,
    })).toBe(false)
  })
})
