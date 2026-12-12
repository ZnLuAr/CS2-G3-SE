import { describe, expect, it } from 'vitest'
import { normalizeRoomInput, sameText } from '../../src/features/courses/venues/validation'

// 增补平面字符在 JS 里占两个 UTF-16 码元，后端按码点计数；校验用 Array.from 对齐。
const SURROGATE_PAIR = '𝕊' // U+1D54A，一个码点、两个码元

describe('场地输入校验', () => {
  it('名称必填：空值与纯空白提示填写，去首尾空白', () => {
    expect(normalizeRoomInput({ name: '', location: '' }).errors.name).toBe('请填写名称。')
    expect(normalizeRoomInput({ name: '   ', location: '' }).errors.name).toBe('请填写名称。')
    expect(normalizeRoomInput({ name: '  操房 A  ', location: '' }).input).toEqual({ name: '操房 A', location: null })
  })

  it('名称按码点限 100 个字符，超长提示', () => {
    expect(normalizeRoomInput({ name: '房'.repeat(101), location: '' }).errors.name).toBe('名称不能超过 100 个字符。')
    expect(normalizeRoomInput({ name: '房'.repeat(100), location: '' }).input).toEqual({ name: '房'.repeat(100), location: null })
    // 101 个码点在 UTF-16 里是 202 个码元，仍按码点计数判超长。
    expect(normalizeRoomInput({ name: SURROGATE_PAIR.repeat(101), location: '' }).errors.name).toBe('名称不能超过 100 个字符。')
    expect(normalizeRoomInput({ name: SURROGATE_PAIR.repeat(100), location: '' }).input)
      .toEqual({ name: SURROGATE_PAIR.repeat(100), location: null })
  })

  it('位置可留空，纯空白规范化为 null，非空去首尾空白且限 200 个码点', () => {
    expect(normalizeRoomInput({ name: '操房 A', location: '' }).input).toEqual({ name: '操房 A', location: null })
    expect(normalizeRoomInput({ name: '操房 A', location: '   ' }).input).toEqual({ name: '操房 A', location: null })
    expect(normalizeRoomInput({ name: '操房 A', location: ' 3 层东侧 ' }).input).toEqual({ name: '操房 A', location: '3 层东侧' })
    expect(normalizeRoomInput({ name: '操房 A', location: '层'.repeat(201) }).errors.location).toBe('位置不能超过 200 个字符。')
    expect(normalizeRoomInput({ name: '操房 A', location: '层'.repeat(200) }).input).toEqual({ name: '操房 A', location: '层'.repeat(200) })
    expect(normalizeRoomInput({ name: '操房 A', location: SURROGATE_PAIR.repeat(201) }).errors.location).toBe('位置不能超过 200 个字符。')
    expect(normalizeRoomInput({ name: '操房 A', location: SURROGATE_PAIR.repeat(200) }).input).toEqual({ name: '操房 A', location: SURROGATE_PAIR.repeat(200) })
  })

  it('任一字段不通过时 input 为 null，通过时 errors 为空对象', () => {
    expect(normalizeRoomInput({ name: '', location: '层'.repeat(201) })).toEqual({
      input: null, errors: { name: '请填写名称。', location: '位置不能超过 200 个字符。' },
    })
    expect(normalizeRoomInput({ name: '操房 A', location: '' })).toEqual({ input: { name: '操房 A', location: null }, errors: {} })
  })

  it('sameText：去首尾空白后比对，纯空白与 null 互相视为相等，大小写敏感', () => {
    expect(sameText('操房 A', ' 操房 A ')).toBe(true)
    expect(sameText('操房 A', '操房 B')).toBe(false)
    expect(sameText('操房 A', '操房 a')).toBe(false)
    // 空值口径：纯空白与 null 都算「没填」，互相相等；填了值和没填不相等。
    expect(sameText(null, '   ')).toBe(true)
    expect(sameText(null, null)).toBe(true)
    expect(sameText('3 层东侧', null)).toBe(false)
  })
})
