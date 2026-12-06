import { describe, expect, it, vi } from 'vitest'
import { createMeasurementApi, isMeasurementComparison, isMeasurementView,
  type MeasurementComparison, type MeasurementView } from '../../src/features/measurements/api'
import type { ApiClient } from '../../src/shared/api/client'
import type { Page } from '../../src/shared/api/types'

const RECORDED = '2026-10-19T02:00:00Z'

export const VIEW: MeasurementView = {
  id: '7', memberId: '12', coachId: '13',
  measuredAt: RECORDED, createdAt: '2026-10-19T03:00:00Z',
  heightCm: '172.00', weightKg: '65.50', bodyFatPct: '21.30',
}

export const COMPARISON: MeasurementComparison = {
  before: { ...VIEW, id: '7' },
  after: { ...VIEW, id: '9', weightKg: '66.70' },
  heightDeltaCm: '0.00', weightDeltaKg: '1.20', bodyFatDeltaPct: null,
}

export const PAGE: Page<MeasurementView> = { items: [VIEW], total: 1, page: 1, pageSize: 20 }

function fakeClient() {
  const request = vi.fn().mockResolvedValue({})
  return { request, client: { request } as unknown as ApiClient }
}

describe('isMeasurementView', () => {
  it('接受合同形状的记录', () => {
    expect(isMeasurementView(VIEW)).toBe(true)
    expect(isMeasurementView({ ...VIEW, bodyFatPct: null })).toBe(true)
  })

  it.each([
    ['缺字段', { ...VIEW, coachId: undefined }],
    ['编号非规范', { ...VIEW, id: '012' }],
    ['编号不是字符串', { ...VIEW, memberId: 12 }],
    ['体脂是数字而不是字符串', { ...VIEW, bodyFatPct: 21.3 }],
    ['体脂一位小数', { ...VIEW, bodyFatPct: '21.3' }],
    ['身高不是两位小数', { ...VIEW, heightCm: '172' }],
    ['身高带前导零', { ...VIEW, heightCm: '0172.00' }],
    ['测量时间缺失', { ...VIEW, measuredAt: '' }],
    ['非对象', 'x'],
    ['null', null],
  ])('拒绝%s', (_name, value) => {
    expect(isMeasurementView(value)).toBe(false)
  })
})

describe('isMeasurementComparison', () => {
  it('接受合同形状的对比结果，体脂差可为 null', () => {
    expect(isMeasurementComparison(COMPARISON)).toBe(true)
    expect(isMeasurementComparison({ ...COMPARISON, bodyFatDeltaPct: '-1.10' })).toBe(true)
  })

  it.each([
    ['before 不是记录', { ...COMPARISON, before: { ...VIEW, id: 7 } }],
    ['差值是数字', { ...COMPARISON, weightDeltaKg: 1.2 }],
    ['体脂差一位小数', { ...COMPARISON, bodyFatDeltaPct: '-1.1' }],
    ['缺身高差', { ...COMPARISON, heightDeltaCm: undefined }],
  ])('拒绝%s', (_name, value) => {
    expect(isMeasurementComparison(value)).toBe(false)
  })
})

describe('createMeasurementApi', () => {
  it('listMeasurements 走 GET /measurements，memberId/page/pageSize 进 query，接取消信号', async () => {
    const { client, request } = fakeClient()
    const signal = new AbortController().signal
    await createMeasurementApi(client).listMeasurements({ memberId: '12', page: 2, pageSize: 50 }, signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/measurements', params: { memberId: '12', page: 2, pageSize: 50 }, signal })
  })

  it('getMeasurement 走 GET /measurements/{id}', async () => {
    const { client, request } = fakeClient()
    await createMeasurementApi(client).getMeasurement('7')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/measurements/7', signal: undefined })
  })

  it('compare 走 GET /measurements/compare，beforeId/afterId 进 query', async () => {
    const { client, request } = fakeClient()
    await createMeasurementApi(client).compare('7', '9')
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/measurements/compare', params: { beforeId: '7', afterId: '9' }, signal: undefined,
    })
  })

  it('recordMeasurement 走 POST /measurements，体脂留空显式为 null，不接取消信号', async () => {
    const { client, request } = fakeClient()
    const input = { memberId: '12', measuredAt: RECORDED, heightCm: '172.00', weightKg: '65.50', bodyFatPct: null }
    await createMeasurementApi(client).recordMeasurement(input)
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/measurements', data: input })
  })
})
