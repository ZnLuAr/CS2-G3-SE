import { describe, expect, it } from 'vitest'
import { durationLabel, normalizeCourseInput } from '../../src/features/courses/templates/validation'

describe('课程模板输入的前端校验（服务层 _normalize_course_input 的镜像）', () => {
  it('通过时返回去掉首尾空白的输入，纯空白的说明变成 null，类型固定私教', () => {
    expect(normalizeCourseInput({ name: '  体态纠正私教课  ', description: ' 一次一节。 ', durationMinutes: ' 60 ' })).toEqual({
      input: { name: '体态纠正私教课', description: '一次一节。', kind: 'private', durationMinutes: 60 }, errors: {},
    })
    expect(normalizeCourseInput({ name: '体态纠正私教课', description: '   ', durationMinutes: '60' }))
      .toEqual({ input: { name: '体态纠正私教课', description: null, kind: 'private', durationMinutes: 60 }, errors: {} })
    expect(durationLabel(60)).toBe('60 分钟')
  })

  it('名称去空白后为空、说明超长、时长为空时各自带提示，输入为 null', () => {
    expect(normalizeCourseInput({ name: '   ', description: '', durationMinutes: '' })).toEqual({
      input: null, errors: { name: '请填写课程名称。', durationMinutes: '请填写默认时长。' },
    })
    expect(normalizeCourseInput({ name: '体态', description: 'x'.repeat(1001), durationMinutes: '60' })).toEqual({
      input: null, errors: { description: '课程说明不能超过 1000 个字符。' },
    })
    expect(normalizeCourseInput({ name: 'a'.repeat(101), description: '', durationMinutes: '60' })).toEqual({
      input: null, errors: { name: '课程名称不能超过 100 个字符。' },
    })
  })

  it('长度按码点计：100 个增补平面字符（占两个码元）的名称仍可通过，101 个不行', () => {
    // U+1F600 在 UTF-16 里是两个码元；后端 Python len() 按码点计，前端要对齐。
    const emoji = '\u{1F600}'
    expect(normalizeCourseInput({ name: emoji.repeat(100), description: '', durationMinutes: '60' }).input)
      .toEqual({ name: emoji.repeat(100), description: null, kind: 'private', durationMinutes: 60 })
    expect(normalizeCourseInput({ name: emoji.repeat(101), description: '', durationMinutes: '60' }))
      .toEqual({ input: null, errors: { name: '课程名称不能超过 100 个字符。' } })
    expect(normalizeCourseInput({ name: '体态', description: emoji.repeat(1000), durationMinutes: '60' }).input?.description)
      .toBe(emoji.repeat(1000))
    expect(normalizeCourseInput({ name: '体态', description: emoji.repeat(1001), durationMinutes: '60' }))
      .toEqual({ input: null, errors: { description: '课程说明不能超过 1000 个字符。' } })
  })

  it('默认时长只接受 1～150 的整数：空、小数、越界、非数字、全角数字都不通过', () => {
    for (const duration of ['', '0', '151', '1.5', 'abc', '６０', '060', '-5', '300']) {
      expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: duration }).errors.durationMinutes)
        .toBe(duration === '' ? '请填写默认时长。' : '默认时长须为 1 至 150 的整数分钟。')
    }
    // 正则不允许前导 0，"060" 不通过；"60" 转成整数。
    expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: '060' }).input).toBeNull()
    expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: '60' }).input?.durationMinutes).toBe(60)
    expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: '1' }).input?.durationMinutes).toBe(1)
    expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: '150' }).input?.durationMinutes).toBe(150)
  })

  it('时长输入里带首尾空白时先去空白再校验', () => {
    expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: ' 60 ' }).input?.durationMinutes).toBe(60)
    expect(normalizeCourseInput({ name: '体态', description: '', durationMinutes: ' 060 ' }).input).toBeNull()
  })
})
