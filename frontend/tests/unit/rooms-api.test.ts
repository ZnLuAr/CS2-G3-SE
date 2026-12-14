import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createRoomApi, isRoomView, type RoomView } from '../../src/features/courses/venues/api'

describe('场地 API 适配', () => {
  it('isRoomView 判断 2xx 响应体是不是合同形状的场地对象', () => {
    const view: RoomView = { id: '13', name: '操房 A', location: '3 层东侧', isActive: true, createdAt: '2026-12-07T12:00:00Z', updatedAt: '2026-12-07T12:00:00Z' }
    expect(isRoomView(view)).toBe(true)
    // 位置未填写的场地显式发 null，同样通过。
    expect(isRoomView({ ...view, location: null, isActive: false })).toBe(true)
    const bad = [
      null, '', {}, { ...view, id: 13 }, { ...view, id: '013' }, { ...view, name: '' },
      { ...view, location: 3 }, { ...view, isActive: 'true' }, { ...view, isActive: undefined },
      { ...view, createdAt: 12 }, { ...view, updatedAt: undefined },
    ]
    for (const value of bad) expect(isRoomView(value), JSON.stringify(value)).toBe(false)
    // 响应体里没有 location 键（undefined）不等于显式 null，同样不通过。
    const { location, ...withoutLocation } = view
    expect(location).toBeTypeOf('string')
    expect(isRoomView(withoutLocation)).toBe(false)
  })

  it('列表请求把筛选与分页作为查询参数发送到 /rooms，未筛选的状态不带参数', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createRoomApi({ request } as unknown as ApiClient)
    await api.listRooms({ page: 2, pageSize: 50, keyword: '操房', isActive: false })
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/rooms', params: { page: 2, pageSize: 50, keyword: '操房', isActive: false },
    })
    await api.listRooms({ page: 1, pageSize: 20, keyword: undefined, isActive: undefined })
    expect(request.mock.calls[1]![0].params).toEqual({ page: 1, pageSize: 20 })
  })

  it('列表请求带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createRoomApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listRooms({ page: 1, pageSize: 20 }, controller.signal)
    expect(request.mock.calls[0]![0].signal).toBe(controller.signal)
    await api.listRooms({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('详情请求使用十进制字符串编号，并带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ id: '9007199254740993' })
    const api = createRoomApi({ request } as unknown as ApiClient)
    await api.getRoom('9007199254740993')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/rooms/9007199254740993' })
    const controller = new AbortController()
    await api.getRoom('9007199254740993', controller.signal)
    expect(request.mock.calls[1]![0]).toEqual({ method: 'GET', url: '/rooms/9007199254740993', signal: controller.signal })
  })

  it('建档与修改都完整提交名称与位置（留空为 null），不带请求编号', async () => {
    const request = vi.fn().mockResolvedValue({ id: '13' })
    const api = createRoomApi({ request } as unknown as ApiClient)
    await api.createRoom({ name: '操房 A', location: '3 层东侧' })
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/rooms', data: { name: '操房 A', location: '3 层东侧' } })
    await api.createRoom({ name: '泳池', location: null })
    // 合同要求 location 键必须带：留空时显式发 null，而不是省略。
    expect(request.mock.calls[1]![0].data).toEqual({ name: '泳池', location: null })
    await api.updateRoom('13', { name: '操房 A', location: null })
    expect(request).toHaveBeenCalledWith({ method: 'PUT', url: '/rooms/13', data: { name: '操房 A', location: null } })
  })

  it('停用与恢复共用 POST /rooms/{id}/active，请求体是目标状态', async () => {
    const request = vi.fn().mockResolvedValue({ id: '7' })
    const api = createRoomApi({ request } as unknown as ApiClient)
    await api.setRoomActive('7', false)
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/rooms/7/active', data: { isActive: false } })
    await api.setRoomActive('7', true)
    expect(request.mock.calls[1]![0]).toEqual({ method: 'POST', url: '/rooms/7/active', data: { isActive: true } })
  })
})
