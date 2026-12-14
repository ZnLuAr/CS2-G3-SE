import { describe, expect, it } from 'vitest'
import {
  decimalInRange, normalizeDecimal, parseListQuery, toLocationQuery,
} from '../../src/features/measurements/listQuery'

describe('normalizeDecimal', () => {
  it.each([
    ['172', '172.00'],
    [' 172.5 ', '172.50'],
    ['172.00', '172.00'],
    ['0', '0.00'],
    ['65.5', '65.50'],
    ['172.105', '172.11'],
    ['172.104', '172.10'],
    ['99.999', '100.00'],
    ['0172', '172.00'],
    ['0065.50', '65.50'],
    ['0172.999', '173.00'],
  ])('%s 规范化为 %s', (raw, expected) => {
    expect(normalizeDecimal(raw)).toBe(expected)
  })

  it.each(['abc', '-1', '1e2', '', '12.', '.5', '172.5.6', '＋1'])('%s 不是数字，返回 null', raw => {
    expect(normalizeDecimal(raw)).toBeNull()
  })
})

describe('decimalInRange', () => {
  it.each([
    ['100.00', 100, 250, true], ['250.00', 100, 250, true], ['99.99', 100, 250, false],
    ['250.01', 100, 250, false], ['30.00', 30, 150, true], ['0.00', 0, 100, true],
    ['100.00', 0, 100, true],
  ])('%s 在 [%s, %s] 内为 %j', (value, min, max, expected) => {
    expect(decimalInRange(value, min, max)).toBe(expected)
  })
})

describe('列表分页查询', () => {
  it('从地址栏读取分页，无效值回落默认', () => {
    expect(parseListQuery({ page: '3', pageSize: '50' })).toEqual({ page: 3, pageSize: 50 })
    expect(parseListQuery({ page: '0', pageSize: '101' })).toEqual({ page: 1, pageSize: 20 })
    expect(parseListQuery({ page: 'abc' })).toEqual({ page: 1, pageSize: 20 })
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20 })
  })

  it('写回地址栏时默认值不带参数', () => {
    expect(toLocationQuery({ page: 1, pageSize: 20 })).toEqual({})
    expect(toLocationQuery({ page: 2, pageSize: 100 })).toEqual({ page: '2', pageSize: '100' })
  })
})
