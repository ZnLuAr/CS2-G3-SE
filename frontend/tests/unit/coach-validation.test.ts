import { describe, expect, it } from 'vitest'
import { normalizeCoachInput } from '../../src/features/courses/coaches/validation'

// 增补平面字符在 JS 里占两个 UTF-16 码元，后端按码点计数；校验用 Array.from 对齐。
const SURROGATE_PAIR = '𝕊' // U+1D54A，一个码点、两个码元

describe('教练输入校验', () => {
  it('姓名必填：空值与纯空白提示填写，去首尾空白', () => {
    expect(normalizeCoachInput({ name: '', phone: '' }).errors.name).toBe('请填写姓名。')
    expect(normalizeCoachInput({ name: '   ', phone: '' }).errors.name).toBe('请填写姓名。')
    expect(normalizeCoachInput({ name: '  林一  ', phone: '' }).input).toEqual({ name: '林一', phone: null })
  })

  it('姓名按码点限 100 个字符，超长提示', () => {
    expect(normalizeCoachInput({ name: '林'.repeat(101), phone: '' }).errors.name).toBe('姓名不能超过 100 个字符。')
    expect(normalizeCoachInput({ name: '林'.repeat(100), phone: '' }).input).toEqual({ name: '林'.repeat(100), phone: null })
    // 101 个码点在 UTF-16 里是 202 个码元，仍按码点计数判超长。
    expect(normalizeCoachInput({ name: SURROGATE_PAIR.repeat(101), phone: '' }).errors.name).toBe('姓名不能超过 100 个字符。')
    expect(normalizeCoachInput({ name: SURROGATE_PAIR.repeat(100), phone: '' }).input)
      .toEqual({ name: SURROGATE_PAIR.repeat(100), phone: null })
  })

  it('联系方式可留空，纯空白规范化为 null，非空去首尾空白且限 32 个码点', () => {
    expect(normalizeCoachInput({ name: '林一', phone: '' }).input).toEqual({ name: '林一', phone: null })
    expect(normalizeCoachInput({ name: '林一', phone: '   ' }).input).toEqual({ name: '林一', phone: null })
    expect(normalizeCoachInput({ name: '林一', phone: ' 13800000000 ' }).input).toEqual({ name: '林一', phone: '13800000000' })
    expect(normalizeCoachInput({ name: '林一', phone: '1'.repeat(33) }).errors.phone).toBe('联系方式不能超过 32 个字符。')
    expect(normalizeCoachInput({ name: '林一', phone: '1'.repeat(32) }).input).toEqual({ name: '林一', phone: '1'.repeat(32) })
    expect(normalizeCoachInput({ name: '林一', phone: SURROGATE_PAIR.repeat(33) }).errors.phone).toBe('联系方式不能超过 32 个字符。')
    expect(normalizeCoachInput({ name: '林一', phone: SURROGATE_PAIR.repeat(32) }).input).toEqual({ name: '林一', phone: SURROGATE_PAIR.repeat(32) })
  })

  it('任一字段不通过时 input 为 null，通过时 errors 为空对象', () => {
    expect(normalizeCoachInput({ name: '', phone: '1'.repeat(33) })).toEqual({
      input: null, errors: { name: '请填写姓名。', phone: '联系方式不能超过 32 个字符。' },
    })
    expect(normalizeCoachInput({ name: '林一', phone: '' })).toEqual({ input: { name: '林一', phone: null }, errors: {} })
  })
})
