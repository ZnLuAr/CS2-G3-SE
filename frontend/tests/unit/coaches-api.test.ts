import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createCoachApi, isCoachView, type CoachView } from '../../src/features/courses/coaches/api'

describe('教练 API 适配', () => {
  it('isCoachView 判断 2xx 响应体是不是合同形状的教练对象', () => {
    const view: CoachView = { id: '13', name: '林一', phone: '13800000000', isActive: true, createdAt: '2026-11-30T12:00:00Z', updatedAt: '2026-11-30T12:00:00Z' }
    expect(isCoachView(view)).toBe(true)
    expect(isCoachView({ ...view, phone: null, isActive: false })).toBe(true)
    const bad = [
      null, '', {}, { ...view, id: 13 }, { ...view, id: '013' }, { ...view, name: '' },
      { ...view, phone: 138 }, { ...view, isActive: 'true' }, { ...view, isActive: undefined },
      { ...view, createdAt: 12 }, { ...view, updatedAt: undefined },
    ]
    for (const value of bad) expect(isCoachView(value), JSON.stringify(value)).toBe(false)
    // 响应体里没有 phone 键（undefined）不等于显式 null，同样不通过。
    const { phone, ...withoutPhone } = view
    expect(phone).toBeTypeOf('string')
    expect(isCoachView(withoutPhone)).toBe(false)
  })

  it('列表请求把筛选与分页作为查询参数发送到 /coaches，未筛选的状态不带参数', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createCoachApi({ request } as unknown as ApiClient)
    await api.listCoaches({ page: 2, pageSize: 50, keyword: '林', isActive: false })
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/coaches', params: { page: 2, pageSize: 50, keyword: '林', isActive: false },
    })
    await api.listCoaches({ page: 1, pageSize: 20, keyword: undefined, isActive: undefined })
    expect(request.mock.calls[1]![0].params).toEqual({ page: 1, pageSize: 20 })
  })

  it('列表请求带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createCoachApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listCoaches({ page: 1, pageSize: 20 }, controller.signal)
    expect(request.mock.calls[0]![0].signal).toBe(controller.signal)
    await api.listCoaches({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('详情请求使用十进制字符串编号，并带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ id: '9007199254740993' })
    const api = createCoachApi({ request } as unknown as ApiClient)
    await api.getCoach('9007199254740993')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/coaches/9007199254740993' })
    const controller = new AbortController()
    await api.getCoach('9007199254740993', controller.signal)
    expect(request.mock.calls[1]![0]).toEqual({ method: 'GET', url: '/coaches/9007199254740993', signal: controller.signal })
  })

  it('建档与修改都完整提交姓名与联系方式（留空为 null），不带请求编号', async () => {
    const request = vi.fn().mockResolvedValue({ id: '13' })
    const api = createCoachApi({ request } as unknown as ApiClient)
    await api.createCoach({ name: '林一', phone: '13800000000' })
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/coaches', data: { name: '林一', phone: '13800000000' } })
    await api.createCoach({ name: '沈一心', phone: null })
    // 合同要求 phone 键必须带：留空时显式发 null，而不是省略。
    expect(request.mock.calls[1]![0].data).toEqual({ name: '沈一心', phone: null })
    await api.updateCoach('13', { name: '林一', phone: null })
    expect(request).toHaveBeenCalledWith({ method: 'PUT', url: '/coaches/13', data: { name: '林一', phone: null } })
  })

  it('停用与恢复共用 POST /coaches/{id}/active，请求体是目标状态', async () => {
    const request = vi.fn().mockResolvedValue({ id: '7' })
    const api = createCoachApi({ request } as unknown as ApiClient)
    await api.setCoachActive('7', false)
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/coaches/7/active', data: { isActive: false } })
    await api.setCoachActive('7', true)
    expect(request.mock.calls[1]![0]).toEqual({ method: 'POST', url: '/coaches/7/active', data: { isActive: true } })
  })
})
