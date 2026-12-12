import { describe, expect, it } from 'vitest'
import { isLogSnapshotInfo } from '../../src/features/operation-logs/api'
import { hasLogFilters, parseLogQuery, toEntryParams, toLogLocationQuery } from '../../src/features/operation-logs/snapshotQuery'
import type { LocationQuery } from 'vue-router'

describe('isLogSnapshotInfo（2xx 响应体形状校验）', () => {
  const valid = {
    snapshotId: 'a'.repeat(32),
    capturedAt: '2026-12-06T02:00:00Z',
    totalCount: 12,
    skippedLines: 0,
    operations: ['member.create'],
  }

  it('接受合同形状的快照信息', () => {
    expect(isLogSnapshotInfo(valid)).toBe(true)
    expect(isLogSnapshotInfo({ ...valid, skippedLines: 3 })).toBe(true)
  })

  it('拒绝非对象、缺字段与形状不对的值', () => {
    expect(isLogSnapshotInfo(null)).toBe(false)
    expect(isLogSnapshotInfo('snapshot')).toBe(false)
    const keys: ReadonlyArray<keyof typeof valid> = ['snapshotId', 'capturedAt', 'totalCount', 'skippedLines', 'operations']
    for (const key of keys) {
      const broken = { ...valid }
      delete broken[key]
      expect(isLogSnapshotInfo(broken), `缺 ${key}`).toBe(false)
    }
  })

  it('拒绝非负整数要求之外的计数与不合法的标识、操作列表', () => {
    expect(isLogSnapshotInfo({ ...valid, totalCount: -1 })).toBe(false)
    expect(isLogSnapshotInfo({ ...valid, skippedLines: 1.5 })).toBe(false)
    expect(isLogSnapshotInfo({ ...valid, snapshotId: 'xyz' })).toBe(false)
    expect(isLogSnapshotInfo({ ...valid, snapshotId: 'A'.repeat(32) })).toBe(false)
    expect(isLogSnapshotInfo({ ...valid, operations: 'member.create' })).toBe(false)
    expect(isLogSnapshotInfo({ ...valid, operations: [1] })).toBe(false)
  })
})

describe('地址栏解析与写回（snapshotQuery）', () => {
  it('有效筛选与分页原样读回', () => {
    const query: LocationQuery = {
      page: '3', pageSize: '50', start: '2026-12-01T08:00', end: '2026-12-02T09:00',
      level: 'WARNING', operation: 'member.create', actorId: '7',
      requestId: '550e8400-e29b-41d4-a716-446655440000',
    }
    const parsed = parseLogQuery(query)
    expect(parsed.page).toBe(3)
    expect(parsed.pageSize).toBe(50)
    expect(parsed.start).toBe('2026-12-01T08:00')
    expect(parsed.level).toBe('WARNING')
    expect(parsed.actorId).toBe('7')
    expect(hasLogFilters(parsed)).toBe(true)
  })

  it('无效值静默回落：页码、每页条数、级别、编号与单边时间窗口', () => {
    const parsed = parseLogQuery({
      page: '0', pageSize: '33', level: 'TRACE', operation: '', actorId: '01',
      requestId: 'not-a-uuid', start: '2026-12-01T08:00',
    })
    expect(parsed.page).toBe(1)
    expect(parsed.pageSize).toBe(20)
    expect(parsed.level).toBeUndefined()
    expect(parsed.actorId).toBe('')
    expect(parsed.requestId).toBe('')
    // 单边窗口整组丢弃，不会拿残缺窗口发请求。
    expect(parsed.start).toBe('')
    expect(parsed.end).toBe('')
    expect(hasLogFilters(parsed)).toBe(false)
  })

  it('空筛选写回空地址栏，默认页码与每页条数不带参数', () => {
    const parsed = parseLogQuery({})
    expect(toLogLocationQuery(parsed)).toEqual({})
    expect(toLogLocationQuery({ ...parsed, page: 2, pageSize: 50 })).toEqual({ page: '2', pageSize: '50' })
    expect(hasLogFilters(parsed)).toBe(false)
  })

  it('转为接口参数：时间按浏览器时区解析成 UTC ISO，空筛选项不发送', () => {
    // TZ=Asia/Shanghai（vitest.config.ts 固定）：08:00 本地即 00:00 UTC。
    const params = toEntryParams({
      ...parseLogQuery({ start: '2026-12-01T08:00', end: '2026-12-02T08:00', level: 'ERROR', actorId: '7' }),
    })
    expect(params.start).toBe('2026-12-01T00:00:00.000Z')
    expect(params.end).toBe('2026-12-02T00:00:00.000Z')
    expect(params.level).toBe('ERROR')
    expect(params.actorId).toBe('7')
    expect(params.operation).toBeUndefined()
    expect(params.requestId).toBeUndefined()
  })
})
