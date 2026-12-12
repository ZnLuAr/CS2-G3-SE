import { describe, expect, it } from 'vitest'
import {
  ENTITLEMENT_GROUPS, formatAmount, formatCount, formatRate, PAYMENT_METHOD_LABELS,
  SALE_KIND_LABELS, SESSION_STATUS_LABELS,
} from '../../src/features/reports/format'
import type { MembershipStatsView } from '../../src/features/reports/api'

describe('formatAmount', () => {
  it('千分位分组且保留两位小数', () => {
    expect(formatAmount('12345.00')).toBe('12,345.00')
    expect(formatAmount('0.00')).toBe('0.00')
    expect(formatAmount('1234567.89')).toBe('1,234,567.89')
    expect(formatAmount('123.45')).toBe('123.45')
  })

  it('不是两位小数字符串时原样返回，不经过浮点', () => {
    expect(formatAmount('abc')).toBe('abc')
    expect(formatAmount('12.3')).toBe('12.3')
    expect(formatAmount('')).toBe('')
    expect(formatAmount('1234')).toBe('1234')
  })
})

describe('formatRate', () => {
  it('"0.8333" → "83.33%"；"0.0000" → "0.00%"；"1.0000" → "100.00%"', () => {
    expect(formatRate('0.8333')).toBe('83.33%')
    expect(formatRate('0.0000')).toBe('0.00%')
    expect(formatRate('1.0000')).toBe('100.00%')
  })

  it('null 或形状不符显示破折号', () => {
    expect(formatRate(null)).toBe('—')
    expect(formatRate('abc')).toBe('—')
    expect(formatRate('0.83')).toBe('—')
    expect(formatRate('0.833')).toBe('—')
  })
})

describe('formatCount', () => {
  it('千分位整数', () => {
    expect(formatCount(0)).toBe('0')
    expect(formatCount(128)).toBe('128')
    expect(formatCount(12345)).toBe('12,345')
  })

  it('非有限数返回 0', () => {
    expect(formatCount(Number.NaN)).toBe('0')
    expect(formatCount(Number.POSITIVE_INFINITY)).toBe('0')
  })
})

describe('枚举中文与权益指标分组', () => {
  it('销售类别、课次状态与支付方式的中文齐全', () => {
    expect(SALE_KIND_LABELS).toEqual({ gym_card: '健身房卡', lesson_package: '私教课包' })
    expect(SESSION_STATUS_LABELS).toEqual({ scheduled: '已排课', completed: '已完成', cancelled: '已取消' })
    expect(PAYMENT_METHOD_LABELS).toEqual({ cash: '现金', card: '刷卡', transfer: '转账' })
  })

  it('ENTITLEMENT_GROUPS 的键都在 MembershipStatsView 上，且恰好覆盖 18 个计数', () => {
    const sample: MembershipStatsView = {
      asOf: '', businessDate: '', activeMemberProfiles: 0, archivedMemberProfiles: 0,
      validDurationGymCardCount: 0, usableVisitGymCardCount: 0, membersWithGymAccess: 0,
      futureDurationGymCards: 0, expiredDurationGymCards: 0, exhaustedVisitGymCards: 0,
      voidGymCards: 0, remainingVisitEntries: 0, activeLessonPackageCount: 0,
      futureLessonPackages: 0, expiredLessonPackages: 0, voidLessonPackages: 0,
      exhaustedLessonPackages: 0, remainingLessons: 0, availableLessons: 0, reservedLessons: 0,
    }
    const keys = ENTITLEMENT_GROUPS.flatMap(group => group.entries.map(([key]) => key))
    expect(new Set(keys).size).toBe(keys.length)
    expect(keys.length).toBe(18)
    for (const key of keys) expect(key in sample).toBe(true)
    expect(ENTITLEMENT_GROUPS.map(group => group.title)).toEqual(['会员档案', '健身房卡', '私教课包'])
  })
})
