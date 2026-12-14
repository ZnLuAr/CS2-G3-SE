import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createEquipmentApi, isEquipmentView, isMaintenanceView, type EquipmentView, type MaintenanceView } from '../../src/features/equipment/api'
import {
  hasListFilters, parseListQuery, toListParams, toLocationQuery, truncateCodePoints,
  equipmentDetailPath, equipmentEditPath, equipmentFaultReportPath, FAULT_REPORT_PATH, faultReportPath,
} from '../../src/features/equipment/listQuery'
import { equipmentRoutes } from '../../src/features/equipment/routes'

const TREADMILL: EquipmentView = {
  id: '9007199254740993', assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区',
  status: 'available', createdAt: '2026-11-30T12:00:00Z', updatedAt: '2026-11-30T12:00:00Z',
}

const RECORD: MaintenanceView = {
  id: '35', equipmentId: '9007199254740993', description: '跑带打滑',
  reportedAt: '2026-12-01T08:00:00Z', resolvedAt: null, operatorId: '7', resolvedBy: null,
}

describe('器械 API 适配', () => {
  it('isEquipmentView 判断 2xx 响应体是不是合同形状的器械对象', () => {
    expect(isEquipmentView(TREADMILL)).toBe(true)
    expect(isEquipmentView({ ...TREADMILL, status: 'maintenance' })).toBe(true)
    expect(isEquipmentView({ ...TREADMILL, status: 'retired' })).toBe(true)
    const bad = [
      null, '', {}, { ...TREADMILL, id: '012' }, { ...TREADMILL, id: 12 }, { ...TREADMILL, assetCode: '' },
      { ...TREADMILL, name: 1 }, { ...TREADMILL, location: null }, { ...TREADMILL, status: 'broken' },
      { ...TREADMILL, createdAt: 12 }, { ...TREADMILL, updatedAt: undefined },
    ]
    for (const value of bad) expect(isEquipmentView(value), JSON.stringify(value)).toBe(false)
  })

  it('isMaintenanceView 判断 2xx 响应体是不是合同形状的维修记录；完成时 resolvedAt 与 resolvedBy 有值', () => {
    expect(isMaintenanceView(RECORD)).toBe(true)
    expect(isMaintenanceView({ ...RECORD, resolvedAt: '2026-12-02T10:00:00Z', resolvedBy: '4' })).toBe(true)
    const bad = [
      null, {}, { ...RECORD, id: '0' }, { ...RECORD, equipmentId: 35 }, { ...RECORD, description: '' },
      { ...RECORD, reportedAt: 12 }, { ...RECORD, resolvedAt: 12 }, { ...RECORD, operatorId: '07' }, { ...RECORD, resolvedBy: 'x' },
    ]
    for (const value of bad) expect(isMaintenanceView(value), JSON.stringify(value)).toBe(false)
  })

  it('列表请求把筛选与分页作为查询参数发送到 /equipment，并带上取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createEquipmentApi({ request } as unknown as ApiClient)
    await api.listEquipment({ page: 2, pageSize: 50, keyword: 'tm', status: 'available' })
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/equipment', params: { page: 2, pageSize: 50, keyword: 'tm', status: 'available' },
    })
    const controller = new AbortController()
    await api.listEquipment({ page: 1, pageSize: 20 }, controller.signal)
    expect(request.mock.calls[1]![0].signal).toBe(controller.signal)
    await api.listEquipment({ page: 1, pageSize: 20 })
    expect(request.mock.calls[2]![0].signal).toBeUndefined()
  })

  it('详情与维修记录请求使用十进制字符串编号，并带上取消信号', async () => {
    const request = vi.fn().mockResolvedValue(TREADMILL)
    const api = createEquipmentApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.getEquipment('9007199254740993', controller.signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/equipment/9007199254740993', signal: controller.signal })
    await api.listMaintenance('9007199254740993', { page: 1, pageSize: 20 })
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/equipment/9007199254740993/maintenance', params: { page: 1, pageSize: 20 } })
  })

  it('建档 POST 与资料修改 PUT 发送 trim 后的请求体，不带取消信号', async () => {
    const request = vi.fn().mockResolvedValue(TREADMILL)
    const api = createEquipmentApi({ request } as unknown as ApiClient)
    await api.createEquipment({ assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区' })
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/equipment', data: { assetCode: 'TM-01', name: '跑步机 01', location: '一楼有氧区' } })
    await api.updateEquipment('9007199254740993', { name: '跑步机 02', location: '二楼力量区' })
    expect(request).toHaveBeenCalledWith({ method: 'PUT', url: '/equipment/9007199254740993', data: { name: '跑步机 02', location: '二楼力量区' } })
    // 写操作没有查询取消的语义，一律不带取消信号。
    expect(request.mock.calls.every(([call]) => !('signal' in call))).toBe(true)
  })

  it('报修、完成维修与报废各自发到资源路径下；完成维修带器械与维修记录两个编号；按请求编号查报修用 GET', async () => {
    const request = vi.fn().mockResolvedValue(RECORD)
    const api = createEquipmentApi({ request } as unknown as ApiClient)
    await api.reportFault('9007199254740993', '跑带打滑', '550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/equipment/9007199254740993/faults',
      data: { description: '跑带打滑', requestId: '550e8400-e29b-41d4-a716-446655440000' },
    })
    await api.finishMaintenance('9007199254740993', '35')
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/equipment/9007199254740993/maintenance/35/finish' })
    await api.retireEquipment('9007199254740993')
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/equipment/9007199254740993/retire' })
    await api.getFaultReportByRequest('550e8400-e29b-41d4-a716-446655440000')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/equipment/faults/by-request/550e8400-e29b-41d4-a716-446655440000' })
  })
})

describe('器械列表查询参数与地址栏互转', () => {
  it('缺省或无效的地址栏参数回落到默认值', () => {
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20, keyword: '', status: undefined })
    expect(parseListQuery({ page: '0', pageSize: '30', status: 'broken', keyword: ['a', 'b'] }))
      .toEqual({ page: 1, pageSize: 20, keyword: '', status: undefined })
    expect(parseListQuery({ keyword: '  tm  ' })).toMatchObject({ keyword: 'tm' })
    expect(parseListQuery({ page: '3', pageSize: '100', keyword: 'a'.repeat(150), status: 'maintenance' }))
      .toEqual({ page: 3, pageSize: 100, keyword: 'a'.repeat(100), status: 'maintenance' })
  })

  it('写回地址栏时省略默认值，转成接口参数时省略空筛选项', () => {
    const defaults = parseListQuery({})
    expect(toLocationQuery(defaults)).toEqual({})
    expect(toListParams(defaults)).toEqual({ page: 1, pageSize: 20 })
    const active = parseListQuery({ page: '2', pageSize: '50', keyword: 'tm', status: 'available' })
    expect(toLocationQuery(active)).toEqual({ page: '2', pageSize: '50', keyword: 'tm', status: 'available' })
    expect(toListParams(active)).toEqual({ page: 2, pageSize: 50, keyword: 'tm', status: 'available' })
    expect(hasListFilters(active)).toBe(true)
    expect(hasListFilters(defaults)).toBe(false)
  })

  it('关键词按 Unicode 码点截断：增补平面字符后面的尾字保留，101 个码点截到 100', () => {
    // 50 个 𝐀（各占两个 UTF-16 单元）加 B 是 51 个码点：按码点计未超限，B 必须保留。
    expect(parseListQuery({ keyword: '𝐀'.repeat(50) + 'B' })).toMatchObject({ keyword: '𝐀'.repeat(50) + 'B' })
    expect(parseListQuery({ keyword: '𝐀'.repeat(101) })).toMatchObject({ keyword: '𝐀'.repeat(100) })
    expect(truncateCodePoints('𝐀'.repeat(50) + 'B', 100)).toBe('𝐀'.repeat(50) + 'B')
    expect(truncateCodePoints('𝐀'.repeat(101), 100)).toBe('𝐀'.repeat(100))
  })

  it('详情、修改与报修路径用器械编号拼接', () => {
    expect(equipmentDetailPath('9007199254740993')).toBe('/equipment/9007199254740993')
    expect(equipmentEditPath('5')).toBe('/admin/equipment/5/edit')
    expect(equipmentFaultReportPath('5')).toBe('/equipment/5/fault-report')
    expect(faultReportPath('9007199254740993')).toBe('/equipment/9007199254740993/fault-report')
  })

  it('报修页的路由模式串与待核实登记用的常量逐字相同', () => {
    const faultReport = equipmentRoutes.find(route => route.title === '器械报修')
    expect(faultReport?.path).toBe(FAULT_REPORT_PATH)
    expect(FAULT_REPORT_PATH).toBe('/equipment/:equipmentId/fault-report')
  })
})
