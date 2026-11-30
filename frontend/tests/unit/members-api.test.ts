import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createMemberApi } from '../../src/features/members/api'
import {
  hasListFilters, parseListQuery, toListParams, toLocationQuery,
} from '../../src/features/members/listQuery'

describe('会员 API 适配', () => {
  it('列表请求把筛选与分页作为查询参数发送到 /members', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createMemberApi({ request } as unknown as ApiClient)
    await api.listMembers({ page: 2, pageSize: 50, keyword: 'ali', status: 'active', memberId: '12' })
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/members', params: { page: 2, pageSize: 50, keyword: 'ali', status: 'active', memberId: '12' },
    })
  })

  it('列表请求带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createMemberApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listMembers({ page: 1, pageSize: 20 }, controller.signal)
    expect(request.mock.calls[0]![0].signal).toBe(controller.signal)
    await api.listMembers({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('详情请求使用十进制字符串编号，并带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ id: '9007199254740993' })
    const api = createMemberApi({ request } as unknown as ApiClient)
    await api.getMember('9007199254740993')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/members/9007199254740993' })
    const controller = new AbortController()
    await api.getMember('9007199254740993', controller.signal)
    expect(request.mock.calls[1]![0]).toEqual({ method: 'GET', url: '/members/9007199254740993', signal: controller.signal })
  })
})

describe('列表查询参数与地址栏互转', () => {
  it('缺省或无效的地址栏参数回落到默认值', () => {
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20, keyword: '', memberId: '', status: undefined })
    expect(parseListQuery({ page: '0', pageSize: '30', status: 'deleted', memberId: '012', keyword: ['a', 'b'] }))
      .toEqual({ page: 1, pageSize: 20, keyword: '', memberId: '', status: undefined })
    expect(parseListQuery({ keyword: '  ali  ' })).toMatchObject({ keyword: 'ali' })
    expect(parseListQuery({ page: '3', pageSize: '100', status: 'archived', memberId: '9223372036854775807', keyword: 'a'.repeat(150) }))
      .toEqual({ page: 3, pageSize: 100, keyword: 'a'.repeat(100), memberId: '9223372036854775807', status: 'archived' })
  })

  it('写回地址栏时省略默认值，转成接口参数时省略空筛选项', () => {
    const defaults = parseListQuery({})
    expect(toLocationQuery(defaults)).toEqual({})
    expect(toListParams(defaults)).toEqual({ page: 1, pageSize: 20 })
    const active = parseListQuery({ page: '2', pageSize: '50', keyword: 'ali', memberId: '12', status: 'active' })
    expect(toLocationQuery(active)).toEqual({ page: '2', pageSize: '50', keyword: 'ali', memberId: '12', status: 'active' })
    expect(toListParams(active)).toEqual({ page: 2, pageSize: 50, keyword: 'ali', memberId: '12', status: 'active' })
    expect(hasListFilters(active)).toBe(true)
    expect(hasListFilters(defaults)).toBe(false)
  })
})
