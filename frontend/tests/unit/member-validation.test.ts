import { describe, expect, it } from 'vitest'
import { canonicalMemberInput, isMemberInput, normalizeMemberInput, sameMemberInput } from '../../src/features/members/validation'

describe('会员资料输入的前端校验（合同 12.3.1，建档与修改资料共用）', () => {
  it('canonicalMemberInput 是修改资料比较原值、提交值与最新值的口径：去首尾空白、留空为 null，不做长度校验', () => {
    expect(canonicalMemberInput({ name: ' 林晓棠 ', phone: ' 13900000002 ' })).toEqual({ name: '林晓棠', phone: '13900000002' })
    expect(canonicalMemberInput({ name: '林晓棠', phone: null })).toEqual({ name: '林晓棠', phone: null })
    expect(canonicalMemberInput({ name: '林晓棠', phone: '   ' })).toEqual({ name: '林晓棠', phone: null })
    // 超长输入原样保留：脏标记只看内容有没有变，长度由 normalizeMemberInput 在提交时判断。
    expect(canonicalMemberInput({ name: 'x'.repeat(101), phone: 'y'.repeat(33) })).toEqual({ name: 'x'.repeat(101), phone: 'y'.repeat(33) })
  })

  it('sameMemberInput 比较规范化后的两项：档案里带空白的原值或 null 联系方式，与去空白后相同的输入视为相同', () => {
    const original = canonicalMemberInput({ name: ' 林晓棠 ', phone: null })
    expect(sameMemberInput(original, canonicalMemberInput({ name: '林晓棠', phone: '' }))).toBe(true)
    expect(sameMemberInput(original, canonicalMemberInput({ name: '林晓棠二', phone: '' }))).toBe(false)
    expect(sameMemberInput(original, canonicalMemberInput({ name: '林晓棠', phone: '13900000002' }))).toBe(false)
    // 只差首尾空白不算改动；只差中间的空白算改动。
    expect(sameMemberInput({ name: '林 晓棠', phone: null }, { name: '林晓棠', phone: null })).toBe(false)
  })
  it('通过时返回去掉首尾空白的输入，留空的联系方式变成 null', () => {
    expect(normalizeMemberInput({ name: '  顾清言 ', phone: ' 13800000001 ' })).toEqual({
      input: { name: '顾清言', phone: '13800000001' }, errors: {},
    })
    expect(normalizeMemberInput({ name: '顾清言', phone: '   ' })).toEqual({ input: { name: '顾清言', phone: null }, errors: {} })
  })

  it('姓名去空白后为空时提示填写，两项都不通过时各自带提示', () => {
    expect(normalizeMemberInput({ name: '   ', phone: '' })).toEqual({ input: null, errors: { name: '请填写姓名。' } })
    expect(normalizeMemberInput({ name: '', phone: 'x'.repeat(33) })).toEqual({
      input: null, errors: { name: '请填写姓名。', phone: '联系方式不能超过 32 个字符。' },
    })
  })

  it('长度按码点计：100 个增补平面字符（占两个码元）的姓名仍可通过，101 个不行', () => {
    // U+1F600 在 UTF-16 里是两个码元；后端 Python len() 按码点计，前端要对齐。
    const emoji = '\u{1F600}'
    expect(normalizeMemberInput({ name: emoji.repeat(100), phone: '' }).input).toEqual({ name: emoji.repeat(100), phone: null })
    expect(normalizeMemberInput({ name: emoji.repeat(101), phone: '' })).toEqual({ input: null, errors: { name: '姓名不能超过 100 个字符。' } })
    expect(normalizeMemberInput({ name: '顾清言', phone: emoji.repeat(32) }).input).toEqual({ name: '顾清言', phone: emoji.repeat(32) })
    expect(normalizeMemberInput({ name: '顾清言', phone: emoji.repeat(33) })).toEqual({ input: null, errors: { phone: '联系方式不能超过 32 个字符。' } })
  })

  it('isMemberInput 判断存储里读回的冻结输入是否仍是合法输入', () => {
    expect(isMemberInput({ name: '顾清言', phone: null })).toBe(true)
    expect(isMemberInput({ name: '顾清言', phone: '13800000001' })).toBe(true)
    expect(isMemberInput({ name: '', phone: null })).toBe(false)
    expect(isMemberInput({ name: '顾清言', phone: '' })).toBe(false)
    expect(isMemberInput({ name: '顾清言' })).toBe(false)
    expect(isMemberInput({ name: '顾清言', phone: 138 })).toBe(false)
    expect(isMemberInput(null)).toBe(false)
  })

  it('isMemberInput 要求读回的值原样通过规范化：纯空白姓名、带首尾空格的记录被拒', () => {
    // 存储里只会有规范化后的值；读到别的形状说明记录被手改过，不能拿去重试。
    expect(isMemberInput({ name: '   ', phone: null })).toBe(false)
    expect(isMemberInput({ name: ' 顾清言', phone: null })).toBe(false)
    expect(isMemberInput({ name: '顾清言 ', phone: '13800000001' })).toBe(false)
    expect(isMemberInput({ name: '顾清言', phone: ' 13800000001 ' })).toBe(false)
    expect(isMemberInput({ name: '顾清言', phone: '   ' })).toBe(false)
  })
})
