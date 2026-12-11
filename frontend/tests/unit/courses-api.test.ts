import { describe, expect, it, vi } from 'vitest'
import { createApp, h } from 'vue'
import type { ApiClient } from '../../src/shared/api/client'
import {
  COURSE_TAG_PATTERN, TAG_VERIFY_MAX_PAGES, createCourseApi, isCourseTagRemoval, isCourseTagView, isCourseView,
  courseApiKey, useCourseApi, type CourseTagRemoval, type CourseTagView, type CourseView,
} from '../../src/features/courses/templates/api'

const CREATED = '2026-10-19T02:00:00Z'
const UPDATED = '2026-10-26T02:00:00Z'
const COURSE: CourseView = {
  id: '7', name: '体态纠正私教课', description: '一次一节，按体测结果调整动作。', kind: 'private', durationMinutes: 60,
  isActive: true, createdAt: CREATED, updatedAt: UPDATED,
}
const TAG: CourseTagView = { courseId: '7', tag: 'fat-loss', createdAt: CREATED }
const REMOVAL: CourseTagRemoval = { courseId: '7', tag: 'fat-loss', removed: true }

describe('课程 API 适配', () => {
  it('isCourseView 判断 2xx 响应体是不是合同形状的课程模板', () => {
    expect(isCourseView(COURSE)).toBe(true)
    expect(isCourseView({ ...COURSE, description: null })).toBe(true)
    expect(isCourseView({ ...COURSE, id: '9007199254740993', isActive: false })).toBe(true)
    const bad = [
      null, '', {}, { ...COURSE, id: '07' }, { ...COURSE, id: 7 }, { ...COURSE, name: '' },
      { ...COURSE, kind: 'group' }, { ...COURSE, durationMinutes: 60.5 }, { ...COURSE, durationMinutes: 151 },
      { ...COURSE, durationMinutes: 0 }, { ...COURSE, isActive: 1 }, { ...COURSE, createdAt: undefined },
    ]
    for (const value of bad) expect(isCourseView(value), JSON.stringify(value)).toBe(false)
  })

  it('isCourseTagView 与 isCourseTagRemoval 判断标签响应体的形状', () => {
    expect(isCourseTagView(TAG)).toBe(true)
    expect(isCourseTagRemoval(REMOVAL)).toBe(true)
    expect(isCourseTagRemoval({ ...REMOVAL, removed: false })).toBe(true)
    const badTags = [null, '', {}, { ...TAG, courseId: '07' }, { ...TAG, tag: '' }, { ...TAG, createdAt: 12 }]
    for (const value of badTags) expect(isCourseTagView(value), JSON.stringify(value)).toBe(false)
    const badRemovals = [null, '', {}, { ...REMOVAL, removed: 'true' }, { ...REMOVAL, tag: 1 }]
    for (const value of badRemovals) expect(isCourseTagRemoval(value), JSON.stringify(value)).toBe(false)
  })

  it('列表请求把筛选与分页原样发送到 /courses，并带上调用方给的取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createCourseApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listCourses({ page: 2, pageSize: 50, keyword: '体态', isActive: false }, controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/courses', params: { page: 2, pageSize: 50, keyword: '体态', isActive: false }, signal: controller.signal,
    })
    await api.listCourses({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('详情请求使用十进制字符串编号并透传取消信号', async () => {
    const request = vi.fn().mockResolvedValue(COURSE)
    const api = createCourseApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.getCourse('9007199254740993', controller.signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/courses/9007199254740993', signal: controller.signal })
  })

  it('创建、修改、状态动作不带请求编号也不带取消信号；状态动作的请求体只有 isActive', async () => {
    const request = vi.fn().mockResolvedValue(COURSE)
    const api = createCourseApi({ request } as unknown as ApiClient)
    const input = { name: '体态纠正私教课', description: null, kind: 'private' as const, durationMinutes: 60 }
    await api.createCourse(input)
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/courses', data: input })
    await api.updateCourse('7', input)
    expect(request).toHaveBeenLastCalledWith({ method: 'PUT', url: '/courses/7', data: input })
    await api.setCourseActive('7', false)
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/courses/7/active', data: { isActive: false } })
    await api.setCourseActive('7', true)
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/courses/7/active', data: { isActive: true } })
    for (const call of request.mock.calls) {
      expect(call[0].requestId).toBeUndefined()
      expect(call[0].signal).toBeUndefined()
    }
  })

  it('标签列表、添加与移除的路径、参数与请求体', async () => {
    const request = vi.fn().mockResolvedValue(TAG)
    const api = createCourseApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listCourseTags('7', { page: 2, pageSize: 50 }, controller.signal)
    expect(request).toHaveBeenLastCalledWith({
      method: 'GET', url: '/courses/7/tags', params: { page: 2, pageSize: 50 }, signal: controller.signal,
    })
    await api.addCourseTag('7', ' fat-loss ')
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/courses/7/tags', data: { tag: ' fat-loss ' } })
    await api.removeCourseTag('7', 'fat-loss')
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/courses/7/tags/remove', data: { tag: 'fat-loss' } })
  })

  it('listAllCourseTags 按页取到 total 为止：三页取完不再发第四次请求', async () => {
    const pageOf = (page: number): { items: CourseTagView[]; total: number; page: number; pageSize: number } => ({
      items: Array.from({ length: 40 }, (_, index) => ({ courseId: '7', tag: `t${page}-${index}`, createdAt: CREATED })),
      total: 110, page, pageSize: 100,
    })
    const request = vi.fn().mockImplementation(({ params }: { params: { page: number } }) => Promise.resolve(pageOf(params.page)))
    const api = createCourseApi({ request } as unknown as ApiClient)
    const items = await api.listAllCourseTags('7')
    // 停止条件在整页取回之后判定，最后一页整页保留，条数可能超出 total（40 × 3 = 120 > 110）。
    expect(items).toHaveLength(120)
    expect(request).toHaveBeenCalledTimes(3)
    for (const [index, call] of request.mock.calls.entries()) expect(call[0].params).toEqual({ page: index + 1, pageSize: 100 })
  })

  it('listAllCourseTags 遇到空页就停', async () => {
    const request = vi.fn()
      .mockResolvedValueOnce({ items: [TAG], total: 5, page: 1, pageSize: 100 })
      .mockResolvedValueOnce({ items: [], total: 5, page: 2, pageSize: 100 })
    const api = createCourseApi({ request } as unknown as ApiClient)
    expect(await api.listAllCourseTags('7')).toEqual([TAG])
    expect(request).toHaveBeenCalledTimes(2)
  })

  it(`listAllCourseTags 超过 ${TAG_VERIFY_MAX_PAGES} 页就停，不再翻下去`, async () => {
    const request = vi.fn().mockImplementation(({ params }: { params: { page: number } }) => Promise.resolve({
      items: Array.from({ length: 100 }, (_, index) => ({ courseId: '7', tag: `t${params.page}-${index}`, createdAt: CREATED })),
      total: 100000, page: params.page, pageSize: 100,
    }))
    const api = createCourseApi({ request } as unknown as ApiClient)
    const items = await api.listAllCourseTags('7')
    expect(items).toHaveLength(100 * TAG_VERIFY_MAX_PAGES)
    expect(request).toHaveBeenCalledTimes(TAG_VERIFY_MAX_PAGES)
  })

  it('listAllCourseTags 遇到形状不对的项直接抛错', async () => {
    const request = vi.fn().mockResolvedValue({ items: [{ ...TAG, tag: '' }], total: 1, page: 1, pageSize: 100 })
    const api = createCourseApi({ request } as unknown as ApiClient)
    await expect(api.listAllCourseTags('7')).rejects.toThrow('课程标签响应格式不正确')
    expect(request).toHaveBeenCalledTimes(1)
  })

  it('COURSE_TAG_PATTERN 的边界：与后端服务层校验同一规则', () => {
    for (const tag of ['a', 'fat-loss', 'hiit_45', 'a'.repeat(32)]) expect(COURSE_TAG_PATTERN.test(tag)).toBe(true)
    for (const tag of ['A', '1abc', '_abc', 'a'.repeat(33), 'a b', '体脂', '']) expect(COURSE_TAG_PATTERN.test(tag)).toBe(false)
  })

  it('useCourseApi 在没有装配时抛错；装配后取到注入的实例', () => {
    const failed = createApp({ setup() {
      expect(() => useCourseApi()).toThrow('课程 API 尚未装配')
      return () => h('div')
    } })
    failed.mount(document.createElement('div'))

    const api = createCourseApi({ request: vi.fn() } as unknown as ApiClient)
    const mounted = createApp({ setup() {
      const resolved = useCourseApi()
      return () => h('div', { 'data-ok': String(resolved === api) })
    } })
    mounted.provide(courseApiKey, api)
    const root = document.createElement('div')
    mounted.mount(root)
    expect(root.querySelector('[data-ok]')?.getAttribute('data-ok')).toBe('true')
  })
})
