import { describe, expect, it, vi } from 'vitest'
import {
  createRecommendationApi,
  invalidRecommendationResponse,
  isRecommendedCoursePage,
  type RecommendedCourseView,
} from '../../src/features/recommendations/api'
import { ApiError } from '../../src/shared/api/errors'

function session(overrides: Record<string, unknown> = {}): Record<string, unknown> {
  return {
    id: '9001',
    course: { id: '21', name: '体态评估体验课', description: null, kind: 'private', durationMinutes: 60, isActive: true, createdAt: '2026-11-21T06:30:00Z', updatedAt: '2026-11-21T06:30:00Z' },
    coach: { id: '13', name: '李教练', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    room: { id: '4', name: '私教室 B', location: '2 层东区', isActive: true, createdAt: '2026-10-01T02:00:00Z', updatedAt: '2026-10-01T02:00:00Z' },
    courseName: '体态评估体验课',
    kind: 'private',
    durationMinutes: 60,
    startsAt: '2099-01-05T02:00:00Z',
    endsAt: '2099-01-05T03:00:00Z',
    capacity: 1,
    occupiedCount: 0,
    availableCount: 1,
    status: 'scheduled',
    createdAt: '2026-11-21T06:30:00Z',
    updatedAt: '2026-11-21T06:30:00Z',
    ...overrides,
  }
}

function recommendation(overrides: Partial<RecommendedCourseView> = {}): RecommendedCourseView {
  return {
    courseId: '21',
    courseName: '体态评估体验课',
    score: 0.8734,
    reason: '与您上过的课程相似',
    upcomingSessions: [session() as never],
    ...overrides,
  }
}

describe('isRecommendedCoursePage（响应体形状校验）', () => {
  it('合同形状的推荐分页通过', () => {
    const page = { items: [recommendation()], total: 7, page: 1, pageSize: 3 }
    expect(isRecommendedCoursePage(page)).toBe(true)
  })

  it('items 为空、total 为 0 的空分页通过（快照未建时的空 Page）', () => {
    expect(isRecommendedCoursePage({ items: [], total: 0, page: 1, pageSize: 3 })).toBe(true)
  })

  it('score 越界时拒绝（合同是 0～1 的排序分）', () => {
    expect(isRecommendedCoursePage({ items: [recommendation({ score: 1.5 })], total: 1, page: 1, pageSize: 3 })).toBe(false)
    expect(isRecommendedCoursePage({ items: [recommendation({ score: -0.1 })], total: 1, page: 1, pageSize: 3 })).toBe(false)
  })

  it('score 不是有限数值时拒绝', () => {
    expect(isRecommendedCoursePage({ items: [recommendation({ score: '0.8' as never })], total: 1, page: 1, pageSize: 3 })).toBe(false)
    expect(isRecommendedCoursePage({ items: [recommendation({ score: Number.NaN })], total: 1, page: 1, pageSize: 3 })).toBe(false)
  })

  it('upcomingSessions 混入残缺课次时拒绝', () => {
    const broken = session()
    delete (broken as Record<string, unknown>).coach
    expect(isRecommendedCoursePage({ items: [recommendation({ upcomingSessions: [broken as never] })], total: 1, page: 1, pageSize: 3 })).toBe(false)
  })

  it('upcomingSessions 不是数组时拒绝', () => {
    expect(isRecommendedCoursePage({ items: [recommendation({ upcomingSessions: 'x' as never })], total: 1, page: 1, pageSize: 3 })).toBe(false)
  })

  it('courseId 不是规范编号、课程名为空、理由缺失时拒绝', () => {
    expect(isRecommendedCoursePage({ items: [recommendation({ courseId: '01' })], total: 1, page: 1, pageSize: 3 })).toBe(false)
    expect(isRecommendedCoursePage({ items: [recommendation({ courseName: '' })], total: 1, page: 1, pageSize: 3 })).toBe(false)
    expect(isRecommendedCoursePage({ items: [{ courseId: '21', courseName: '课', score: 0.5 }], total: 1, page: 1, pageSize: 3 })).toBe(false)
  })

  it('total 非整数或 page、pageSize 非法时拒绝', () => {
    expect(isRecommendedCoursePage({ items: [], total: 1.5, page: 1, pageSize: 3 })).toBe(false)
    expect(isRecommendedCoursePage({ items: [], total: 0, page: 0, pageSize: 3 })).toBe(false)
    expect(isRecommendedCoursePage({ items: [], total: 0, page: 1, pageSize: 0 })).toBe(false)
  })

  it('非对象响应体拒绝', () => {
    expect(isRecommendedCoursePage(null)).toBe(false)
    expect(isRecommendedCoursePage('page')).toBe(false)
  })
})

describe('invalidRecommendationResponse', () => {
  it('返回可继续的读取失败，消息不携带响应内容', () => {
    const error = invalidRecommendationResponse()
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(200)
    expect(error.payload.action).toBe('continue')
    expect(error.payload.errorType).toBe('InvalidResponse')
    expect(error.message).toBe('推荐数据格式不正确，请稍后重试。')
    expect(error.payload.requestId).toBeNull()
    expect(error.payload.recordId).toBeNull()
  })
})

describe('createRecommendationApi', () => {
  it('listRecommendations 用 GET /recommendations 发送 memberId 与 topN，透传取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 3 })
    const controller = new AbortController()
    const api = createRecommendationApi({ request } as never)
    await api.listRecommendations({ memberId: '12', topN: 5 }, controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET',
      url: '/recommendations',
      params: { memberId: '12', topN: 5 },
      signal: controller.signal,
    })
  })
})
