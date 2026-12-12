import { describe, expect, it } from 'vitest'
import { hasListFilters, parseListQuery, toListParams, toLocationQuery } from '../../src/features/courses/venues/listQuery'

describe('场地列表查询参数与地址栏互转', () => {
  it('缺省或无效的地址栏参数回落到默认值', () => {
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20, keyword: '', isActive: undefined })
    expect(parseListQuery({ page: '0', pageSize: '30', isActive: 'yes', keyword: ['操', '房'] }))
      .toEqual({ page: 1, pageSize: 20, keyword: '', isActive: undefined })
    expect(parseListQuery({ page: 'x', pageSize: '50' })).toMatchObject({ page: 1, pageSize: 50 })
    expect(parseListQuery({ keyword: '  操房 A  ' })).toMatchObject({ keyword: '操房 A' })
    expect(parseListQuery({ page: '3', pageSize: '100', isActive: 'false', keyword: '房'.repeat(150) }))
      .toEqual({ page: 3, pageSize: 100, keyword: '房'.repeat(100), isActive: false })
  })

  it('启用状态只认 true / false，其余取值当作未筛选', () => {
    expect(parseListQuery({ isActive: 'true' }).isActive).toBe(true)
    expect(parseListQuery({ isActive: 'false' }).isActive).toBe(false)
    expect(parseListQuery({ isActive: '' }).isActive).toBeUndefined()
    expect(parseListQuery({ isActive: 'TRUE' }).isActive).toBeUndefined()
    expect(parseListQuery({}).isActive).toBeUndefined()
  })

  it('写回地址栏时省略默认值，转成接口参数时省略空筛选项', () => {
    const defaults = parseListQuery({})
    expect(toLocationQuery(defaults)).toEqual({})
    expect(toListParams(defaults)).toEqual({ page: 1, pageSize: 20 })
    const active = parseListQuery({ page: '2', pageSize: '50', keyword: '操房', isActive: 'false' })
    expect(toLocationQuery(active)).toEqual({ page: '2', pageSize: '50', keyword: '操房', isActive: 'false' })
    expect(toListParams(active)).toEqual({ page: 2, pageSize: 50, keyword: '操房', isActive: false })
    expect(hasListFilters(active)).toBe(true)
    expect(hasListFilters(defaults)).toBe(false)
    // 只有状态算筛选；关键词去掉后地址栏里只剩状态。
    const statusOnly = parseListQuery({ isActive: 'true' })
    expect(hasListFilters(statusOnly)).toBe(true)
    expect(toLocationQuery(statusOnly)).toEqual({ isActive: 'true' })
  })
})
