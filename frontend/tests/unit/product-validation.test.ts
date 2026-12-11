import { describe, expect, it } from 'vitest'
import {
  normalizeDurationInput, normalizeLessonPackageInput, normalizeVisitInput,
  sameDurationTerms, sameLessonPackageTerms, sameVisitTerms,
} from '../../src/features/products/validation'

describe('产品表单校验与规范化', () => {
  it('期限卡：名称去首尾空白、价格补足两位小数、天数是 1 以上的整数', () => {
    const ok = normalizeDurationInput({ name: ' 30 天期限卡 ', price: '399', validDays: '30', startPolicy: 'append' })
    expect(ok.errors).toEqual({})
    expect(ok.input).toEqual({ kind: 'duration', name: '30 天期限卡', price: '399.00', validDays: 30, startPolicy: 'append' })
  })

  it('期限卡：空名称、超长名称、坏价格、坏天数分别给对应字段的提示', () => {
    const empty = normalizeDurationInput({ name: '   ', price: '399.00', validDays: '30', startPolicy: 'immediate' })
    expect(empty.input).toBeNull()
    expect(empty.errors.name).toBe('产品名称不能为空，且不超过 100 个字符。')
    const long = normalizeDurationInput({ name: '卡'.repeat(101), price: '399.00', validDays: '30', startPolicy: 'immediate' })
    expect(long.errors.name).toBe('产品名称不能为空，且不超过 100 个字符。')
    // 100 个码点（含增补平面字符）不超长：后端按码点计长，前端保持同一口径。
    const edge = normalizeDurationInput({ name: '🏋'.repeat(50) + '卡'.repeat(50), price: '399.00', validDays: '30', startPolicy: 'immediate' })
    expect(edge.errors.name).toBeUndefined()
    const badPrice = normalizeDurationInput({ name: '卡', price: '0.00', validDays: '30', startPolicy: 'immediate' })
    expect(badPrice.errors.price).toBe('产品价格格式不合法，最多两位小数，且不低于 0.01。')
    // 前端与后端同一规则：不允许前导零；整数位数不超过 8。
    expect(normalizeDurationInput({ name: '卡', price: '01.00', validDays: '30', startPolicy: 'immediate' }).errors.price).toBeDefined()
    expect(normalizeDurationInput({ name: '卡', price: '-1.00', validDays: '30', startPolicy: 'immediate' }).errors.price).toBeDefined()
    expect(normalizeDurationInput({ name: '卡', price: '123456789.00', validDays: '30', startPolicy: 'immediate' }).errors.price).toBeDefined()
    // 整数价格合法，发送前补足两位。
    expect(normalizeDurationInput({ name: '卡', price: '1', validDays: '30', startPolicy: 'immediate' }).input).toEqual({ kind: 'duration', name: '卡', price: '1.00', validDays: 30, startPolicy: 'immediate' })
    const badDays = normalizeDurationInput({ name: '卡', price: '399.00', validDays: '0', startPolicy: 'immediate' })
    expect(badDays.input).toBeNull()
    expect(badDays.errors.validDays).toBe('有效天数必须是 1 以上的整数。')
    expect(normalizeDurationInput({ name: '卡', price: '399.00', validDays: 'abc', startPolicy: 'immediate' }).errors.validDays).toBeDefined()
    // 多个字段同时出错：各自都有提示。
    const many = normalizeDurationInput({ name: '', price: '', validDays: '', startPolicy: 'immediate' })
    expect(Object.keys(many.errors).sort()).toEqual(['name', 'price', 'validDays'])
  })

  it('次卡：入场次数是 1 以上的整数', () => {
    const ok = normalizeVisitInput({ name: '次卡', price: '599.5', totalEntries: '30' })
    expect(ok.input).toEqual({ kind: 'visit', name: '次卡', price: '599.50', totalEntries: 30 })
    const bad = normalizeVisitInput({ name: '次卡', price: '599.00', totalEntries: '2.5' })
    expect(bad.errors.totalEntries).toBe('入场次数必须是 1 以上的整数。')
  })

  it('私教课包：有效天数留空表示长期有效（null），填了就按整数校验', () => {
    const open = normalizeLessonPackageInput({ name: '课包', price: '2999.00', lessonCredits: '10', validDays: '' })
    expect(open.input).toEqual({ name: '课包', price: '2999.00', lessonCredits: 10, validDays: null })
    const closed = normalizeLessonPackageInput({ name: '课包', price: '2999.00', lessonCredits: '10', validDays: '180' })
    expect(closed.input).toEqual({ name: '课包', price: '2999.00', lessonCredits: 10, validDays: 180 })
    const bad = normalizeLessonPackageInput({ name: '课包', price: '2999.00', lessonCredits: '10', validDays: '-3' })
    expect(bad.errors.validDays).toBe('有效天数必须是 1 以上的整数，或留空表示长期有效。')
    const badCredits = normalizeLessonPackageInput({ name: '课包', price: '2999.00', lessonCredits: '', validDays: '' })
    expect(badCredits.errors.lessonCredits).toBe('课节数必须是 1 以上的整数。')
  })

  it('同值判定用于建档结果未知后的核对：全等才是一致，任何条款字段不同都算不一致', () => {
    const durationInput = { kind: 'duration', name: '期限卡', price: '399.00', validDays: 30, startPolicy: 'immediate' } as const
    expect(sameDurationTerms(durationInput, { name: '期限卡', price: '399.00', validDays: 30, startPolicy: 'immediate' })).toBe(true)
    expect(sameDurationTerms(durationInput, { name: '期限卡', price: '399.00', validDays: 30, startPolicy: 'append' })).toBe(false)
    expect(sameDurationTerms(durationInput, { name: '期限卡', price: '399.0', validDays: 30, startPolicy: 'immediate' })).toBe(false)
    const visitInput = { kind: 'visit', name: '次卡', price: '599.00', totalEntries: 30 } as const
    expect(sameVisitTerms(visitInput, { name: '次卡', price: '599.00', totalEntries: 30 })).toBe(true)
    expect(sameVisitTerms(visitInput, { name: '次卡', price: '599.00', totalEntries: 29 })).toBe(false)
    const packageInput = { name: '课包', price: '2999.00', lessonCredits: 10, validDays: null } as const
    expect(sameLessonPackageTerms(packageInput, { name: '课包', price: '2999.00', lessonCredits: 10, validDays: null })).toBe(true)
    expect(sameLessonPackageTerms(packageInput, { name: '课包', price: '2999.00', lessonCredits: 10, validDays: 180 })).toBe(false)
  })
})
