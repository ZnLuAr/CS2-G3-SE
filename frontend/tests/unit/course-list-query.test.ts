import { describe, expect, it } from 'vitest'
import { hasListFilters, parseListQuery, toListParams, toLocationQuery } from '../../src/features/courses/templates/listQuery'

describe('课程列表的地址栏参数读写', () => {
  it('空查询给默认值：第 1 页、每页 20、全部状态、没有关键词', () => {
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20, keyword: '', isActive: undefined })
  })

  it('非法值各自静默回落：页码不是正整数、每页条数不在档、状态不是布尔', () => {
    expect(parseListQuery({ page: 'abc' })).toMatchObject({ page: 1 })
    expect(parseListQuery({ page: '0' })).toMatchObject({ page: 1 })
    expect(parseListQuery({ page: '1.5' })).toMatchObject({ page: 1 })
    expect(parseListQuery({ pageSize: '30' })).toMatchObject({ pageSize: 20 })
    expect(parseListQuery({ isActive: 'maybe' })).toMatchObject({ isActive: undefined })
    expect(parseListQuery({ isActive: 'true' })).toMatchObject({ isActive: true })
    expect(parseListQuery({ isActive: 'false' })).toMatchObject({ isActive: false })
  })

  it('关键词去首尾空白，超过 100 个字符截断', () => {
    expect(parseListQuery({ keyword: '  体态  ' })).toMatchObject({ keyword: '体态' })
    expect(parseListQuery({ keyword: 'a'.repeat(150) })).toMatchObject({ keyword: 'a'.repeat(100) })
  })

  it('写回地址栏时默认值不带参数', () => {
    expect(toLocationQuery(parseListQuery({}))).toEqual({})
    expect(toLocationQuery(parseListQuery({ page: '2', pageSize: '50', keyword: '体态', isActive: 'false' })))
      .toEqual({ page: '2', pageSize: '50', keyword: '体态', isActive: 'false' })
    expect(toLocationQuery(parseListQuery({ isActive: 'true' }))).toEqual({ isActive: 'true' })
  })

  it('hasListFilters 只认关键词与状态，翻页不算筛选', () => {
    expect(hasListFilters(parseListQuery({}))).toBe(false)
    expect(hasListFilters(parseListQuery({ page: '3' }))).toBe(false)
    expect(hasListFilters(parseListQuery({ keyword: '体态' }))).toBe(true)
    expect(hasListFilters(parseListQuery({ isActive: 'true' }))).toBe(true)
  })

  it('toListParams 空筛选项不带键', () => {
    expect(toListParams(parseListQuery({}))).toEqual({ page: 1, pageSize: 20 })
    expect(toListParams(parseListQuery({ page: '3', pageSize: '100', keyword: '体态', isActive: 'true' })))
      .toEqual({ page: 3, pageSize: 100, keyword: '体态', isActive: true })
    expect(toListParams(parseListQuery({ keyword: '  ' }))).toEqual({ page: 1, pageSize: 20 })
  })
})
