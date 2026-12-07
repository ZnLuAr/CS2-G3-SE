import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createMemberApi, isMemberView, type MemberView } from '../../src/features/members/api'
import {
  hasListFilters, parseListQuery, toListParams, toLocationQuery,
} from '../../src/features/members/listQuery'

describe('会员 API 适配', () => {
  it('isMemberView 判断 2xx 响应体是不是合同形状的会员对象', () => {
    const view: MemberView = { id: '1062', name: '顾清言', phone: '13800000001', status: 'active', archivedAt: null, createdAt: '2026-11-30T12:00:00Z', updatedAt: '2026-11-30T12:00:00Z' }
    expect(isMemberView(view)).toBe(true)
    expect(isMemberView({ ...view, phone: null, status: 'archived', archivedAt: '2026-11-30T12:00:00Z' })).toBe(true)
    const bad = [
      null, '', {}, { ...view, id: '012' }, { ...view, id: 1062 }, { ...view, name: '' }, { ...view, phone: 138 },
      { ...view, status: 'deleted' }, { ...view, archivedAt: 12 }, { ...view, createdAt: undefined },
    ]
    for (const value of bad) expect(isMemberView(value), JSON.stringify(value)).toBe(false)
  })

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

  it('建档 POST 把姓名、联系方式（留空为 null）与请求编号一起发到 /members', async () => {
    const request = vi.fn().mockResolvedValue({ id: '1062' })
    const api = createMemberApi({ request } as unknown as ApiClient)
    await api.createMember({ name: '顾清言', phone: '13800000001' }, '550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/members', data: { name: '顾清言', phone: '13800000001', requestId: '550e8400-e29b-41d4-a716-446655440000' },
    })
    await api.createMember({ name: '沈一心', phone: null }, '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d')
    // 合同要求 phone 键必须带：留空时显式发 null，而不是省略。
    expect(request.mock.calls[1]![0].data).toEqual({ name: '沈一心', phone: null, requestId: '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d' })
  })

  it('按请求编号核实建档结果时 GET /members/by-request/{requestId}', async () => {
    const request = vi.fn().mockResolvedValue({ id: '1062' })
    const api = createMemberApi({ request } as unknown as ApiClient)
    await api.getMemberByRequest('550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/members/by-request/550e8400-e29b-41d4-a716-446655440000' })
  })

  it('修改资料 PUT 只把姓名与联系方式发到 /members/{id}，不带请求编号，留空的联系方式显式为 null，可选的取消信号透传', async () => {
    const request = vi.fn().mockResolvedValue({ id: '9007199254740993' })
    const api = createMemberApi({ request } as unknown as ApiClient)
    await api.updateMember('9007199254740993', { name: '林晓棠（已更新）', phone: '13900000002' })
    expect(request).toHaveBeenCalledWith({
      method: 'PUT', url: '/members/9007199254740993', data: { name: '林晓棠（已更新）', phone: '13900000002' },
    })
    await api.updateMember('9007199254740993', { name: '沈一心', phone: null })
    expect(request.mock.calls[1]![0].data).toEqual({ name: '沈一心', phone: null })
    const controller = new AbortController()
    await api.updateMember('9007199254740993', { name: '沈一心', phone: null }, controller.signal)
    expect(request.mock.calls[2]![0]).toEqual({
      method: 'PUT', url: '/members/9007199254740993', data: { name: '沈一心', phone: null }, signal: controller.signal,
    })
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
