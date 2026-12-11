import { describe, expect, it } from 'vitest'
import {
  ASSET_CODE_MAX_LENGTH, DESCRIPTION_MAX_LENGTH, LOCATION_MAX_LENGTH, NAME_MAX_LENGTH,
  isFaultReportInput, normalizeDescription, normalizeEquipmentInput, normalizeEquipmentUpdateInput,
} from '../../src/features/equipment/validation'

describe('器械表单校验', () => {
  it('建档校验去首尾空白，通过时返回三个值都已 trim 的输入', () => {
    expect(normalizeEquipmentInput({ assetCode: ' TM-01 ', name: ' 跑步机 01 ', location: ' 一楼有氧区 ' }))
      .toEqual({ input: { assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区' }, errors: {} })
  })

  it('建档校验的空值文案按字段给出，不发请求', () => {
    const { input, errors } = normalizeEquipmentInput({ assetCode: '  ', name: '', location: '  ' })
    expect(input).toBeNull()
    expect(errors).toEqual({ assetCode: '请填写资产编号。', name: '请填写名称。', location: '请填写位置。' })
  })

  it('长度按码点计：增补平面字符算一个字，边界值 50 / 100 通过、加一被拒', () => {
    const surrogate = '𝐀'.repeat(ASSET_CODE_MAX_LENGTH)
    expect(normalizeEquipmentInput({ assetCode: surrogate, name: '跑', location: '跑' }).input?.assetCode).toBe(surrogate)
    expect(normalizeEquipmentInput({ assetCode: '𝐀'.repeat(ASSET_CODE_MAX_LENGTH + 1), name: '跑', location: '跑' }).errors.assetCode)
      .toBe(`资产编号不能超过 ${ASSET_CODE_MAX_LENGTH} 个字符。`)
    expect(normalizeEquipmentInput({ assetCode: 'TM-01', name: '名'.repeat(NAME_MAX_LENGTH), location: '跑' }).input?.name).toHaveLength(NAME_MAX_LENGTH)
    expect(normalizeEquipmentInput({ assetCode: 'TM-01', name: '名'.repeat(NAME_MAX_LENGTH + 1), location: '跑' }).errors.name)
      .toBe(`名称不能超过 ${NAME_MAX_LENGTH} 个字符。`)
    expect(normalizeEquipmentInput({ assetCode: 'TM-01', name: '跑', location: '区'.repeat(LOCATION_MAX_LENGTH + 1) }).errors.location)
      .toBe(`位置不能超过 ${LOCATION_MAX_LENGTH} 个字符。`)
  })

  it('修改资料校验只看名称与位置，规则与建档一致', () => {
    expect(normalizeEquipmentUpdateInput({ name: ' 跑步机 02 ', location: ' 二楼力量区 ' }))
      .toEqual({ input: { name: '跑步机 02', location: '二楼力量区' }, errors: {} })
    expect(normalizeEquipmentUpdateInput({ name: ' ', location: '' })).toEqual({
      input: null,
      errors: { name: '请填写名称。', location: '请填写位置。' },
    })
    expect(normalizeEquipmentUpdateInput({ name: '跑', location: '区'.repeat(LOCATION_MAX_LENGTH) }).errors).toEqual({})
  })

  it('报修描述去首尾空白，1～1000 字通过，空值与加一各有文案', () => {
    expect(normalizeDescription('  跑带打滑，速度调不上去。  ')).toEqual({ description: '跑带打滑，速度调不上去。', errors: {} })
    expect(normalizeDescription('   ')).toEqual({ description: null, errors: { description: '请填写故障描述。' } })
    expect(normalizeDescription('故'.repeat(DESCRIPTION_MAX_LENGTH)).description).toHaveLength(DESCRIPTION_MAX_LENGTH)
    expect(normalizeDescription('故'.repeat(DESCRIPTION_MAX_LENGTH + 1)).errors.description)
      .toBe(`故障描述不能超过 ${DESCRIPTION_MAX_LENGTH} 个字符。`)
  })

  it('报修输入的读回校验要求器械编号合法、描述是规范化后的原值', () => {
    expect(isFaultReportInput({ equipmentId: '9007199254740993', description: '跑带打滑，速度调不上去。' })).toBe(true)
    const bad = [
      null, '跑带打滑', {},
      { equipmentId: '012', description: '跑带打滑' },
      { equipmentId: 6, description: '跑带打滑' },
      { equipmentId: '6', description: ' 跑带打滑' },
      { equipmentId: '6', description: '' },
      { equipmentId: '6', description: '故'.repeat(DESCRIPTION_MAX_LENGTH + 1) },
    ]
    for (const value of bad) expect(isFaultReportInput(value), JSON.stringify(value)).toBe(false)
  })
})
