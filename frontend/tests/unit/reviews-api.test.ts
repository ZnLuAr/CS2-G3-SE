import { describe, expect, it, vi } from 'vitest'
import { createReviewApi, isReviewView, type ReviewView } from '../../src/features/reviews/api'

const CREATED = '2026-10-19T02:00:00Z'

const REVIEW: ReviewView = {
  id: '9007199254740993', bookingId: '8', memberId: '11', sessionId: '5', coachId: '13',
  rating: 4, comment: '教练很专业', createdAt: CREATED,
}

function client(request: ReturnType<typeof vi.fn>) {
  return { request } as unknown as Parameters<typeof createReviewApi>[0]
}

describe('评价 API 适配（模拟响应）', () => {
  it('isReviewView 接受合同形状的响应体（含大整数编号字符串）', () => {
    expect(isReviewView(REVIEW)).toBe(true)
    expect(isReviewView({ ...REVIEW, rating: 1, comment: '' })).toBe(true)
    expect(isReviewView({ ...REVIEW, rating: 5 })).toBe(true)
  })

  it('isReviewView 拒绝形状不对的响应体：rating 越界、非整数、非字符串留言、编号不合法', () => {
    expect(isReviewView(null)).toBe(false)
    expect(isReviewView({})).toBe(false)
    expect(isReviewView({ ...REVIEW, id: '01' })).toBe(false)
    expect(isReviewView({ ...REVIEW, bookingId: 8 })).toBe(false)
    expect(isReviewView({ ...REVIEW, rating: 0 })).toBe(false)
    expect(isReviewView({ ...REVIEW, rating: 6 })).toBe(false)
    expect(isReviewView({ ...REVIEW, rating: 4.5 })).toBe(false)
    expect(isReviewView({ ...REVIEW, comment: null })).toBe(false)
    expect(isReviewView({ ...REVIEW, createdAt: 0 })).toBe(false)
  })

  it('listReviews 与 getReview 是 GET，提交不带多余字段也不带 requestId', () => {
    const request = vi.fn().mockResolvedValue(REVIEW)
    const api = createReviewApi(client(request))
    void api.listReviews({ page: 2, pageSize: 50, memberId: '12', coachId: '13' })
    expect(request).toHaveBeenLastCalledWith({
      method: 'GET', url: '/reviews', params: { page: 2, pageSize: 50, memberId: '12', coachId: '13' }, signal: undefined,
    })
    void api.getReview('12')
    expect(request).toHaveBeenLastCalledWith({ method: 'GET', url: '/reviews/12', signal: undefined })
    void api.createReview({ bookingId: '8', rating: 4, comment: ' 教练很专业 ' })
    expect(request).toHaveBeenLastCalledWith({
      method: 'POST', url: '/reviews', data: { bookingId: '8', rating: 4, comment: ' 教练很专业 ' },
    })
  })
})
