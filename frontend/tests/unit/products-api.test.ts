import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import {
  createProductsApi, isDurationGymCardProductView, isGymCardProductPage, isGymCardProductView,
  isLessonPackageProductPage, isLessonPackageProductView, isVisitGymCardProductView,
  productKindLabel, productTermsText, productTypeOf,
  type DurationGymCardProductView, type LessonPackageProductView, type VisitGymCardProductView,
} from '../../src/features/products/api'
import {
  hasListFilters, parseListQuery, productCreatePath, productDetailPath, productEditPath,
  toListParams, toLocationQuery,
} from '../../src/features/products/listQuery'

const TS = '2026-12-01T02:00:00Z'
const DURATION: DurationGymCardProductView = {
  kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
  startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
}
const VISIT: VisitGymCardProductView = {
  kind: 'visit', id: '13', name: '30 次入场卡', price: '599.00', totalEntries: 30,
  isSaleEnabled: false, createdAt: TS, updatedAt: TS,
}
const PACKAGE: LessonPackageProductView = {
  id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
  isSaleEnabled: true, createdAt: TS, updatedAt: TS,
}

describe('产品视图守卫', () => {
  it('isDurationGymCardProductView 接受合同形状的期限卡，拒绝缺字段、坏值与多余开关', () => {
    expect(isDurationGymCardProductView(DURATION)).toBe(true)
    const bad = [
      null, '', VISIT, PACKAGE,
      { ...DURATION, id: '012' }, { ...DURATION, id: 12 }, { ...DURATION, name: '' },
      { ...DURATION, price: 399 }, { ...DURATION, validDays: 0 }, { ...DURATION, validDays: 3.5 },
      { ...DURATION, startPolicy: 'later' }, { ...DURATION, isSaleEnabled: 'yes' },
      { ...DURATION, isGiftEnabled: undefined }, { ...DURATION, createdAt: 12 },
    ]
    for (const value of bad) expect(isDurationGymCardProductView(value), JSON.stringify(value)).toBe(false)
  })

  it('isVisitGymCardProductView 接受次卡，且响应里多出赠送或期限字段时拒绝', () => {
    expect(isVisitGymCardProductView(VISIT)).toBe(true)
    expect(isVisitGymCardProductView({ ...VISIT, isGiftEnabled: true })).toBe(false)
    expect(isVisitGymCardProductView({ ...VISIT, validDays: 30 })).toBe(false)
    expect(isVisitGymCardProductView({ ...VISIT, startPolicy: 'append' })).toBe(false)
    expect(isVisitGymCardProductView({ ...VISIT, totalEntries: 0 })).toBe(false)
    expect(isVisitGymCardProductView({ ...VISIT, kind: 'duration' })).toBe(false)
  })

  it('isLessonPackageProductView 接受课包，validDays 允许 null（长期有效）但不允许其他坏值', () => {
    expect(isLessonPackageProductView(PACKAGE)).toBe(true)
    expect(isLessonPackageProductView({ ...PACKAGE, validDays: 180 })).toBe(true)
    expect(isLessonPackageProductView({ ...PACKAGE, validDays: 0 })).toBe(false)
    expect(isLessonPackageProductView({ ...PACKAGE, lessonCredits: 0 })).toBe(false)
    expect(isLessonPackageProductView({ ...PACKAGE, kind: 'duration' })).toBe(true)
  })

  it('isGymCardProductView 按 kind 分派；分页守卫要求 items、total、page、pageSize 齐全且元素逐个合规', () => {
    expect(isGymCardProductView(DURATION)).toBe(true)
    expect(isGymCardProductView(VISIT)).toBe(true)
    expect(isGymCardProductView(PACKAGE)).toBe(false)
    expect(isGymCardProductPage({ items: [DURATION, VISIT], total: 2, page: 1, pageSize: 20 })).toBe(true)
    expect(isGymCardProductPage({ items: [PACKAGE], total: 1, page: 1, pageSize: 20 })).toBe(false)
    expect(isGymCardProductPage({ items: [], total: -1, page: 1, pageSize: 20 })).toBe(false)
    expect(isLessonPackageProductPage({ items: [PACKAGE], total: 1, page: 1, pageSize: 100 })).toBe(true)
    expect(isLessonPackageProductPage({ items: [DURATION], total: 1, page: 1, pageSize: 20 })).toBe(false)
    expect(isLessonPackageProductPage({ items: [], total: 0, page: 0, pageSize: 20 })).toBe(false)
  })
})

describe('产品展示助手', () => {
  it('productTypeOf 按 kind 字段分域；productKindLabel 给出三类徽标文字', () => {
    expect(productTypeOf(DURATION)).toBe('gym-card')
    expect(productTypeOf(VISIT)).toBe('gym-card')
    expect(productTypeOf(PACKAGE)).toBe('lesson-package')
    expect(productKindLabel(DURATION)).toBe('期限卡')
    expect(productKindLabel(VISIT)).toBe('次卡')
    expect(productKindLabel(PACKAGE)).toBe('私教课包')
  })

  it('productTermsText 用同一句式给列表条款列与详情条款行', () => {
    expect(productTermsText(DURATION)).toBe('有效 30 天 · 立即生效')
    expect(productTermsText({ ...DURATION, startPolicy: 'append' })).toBe('有效 30 天 · 并入当前有效期')
    expect(productTermsText(VISIT)).toBe('30 次入场')
    expect(productTermsText(PACKAGE)).toBe('10 节 · 长期有效')
    expect(productTermsText({ ...PACKAGE, validDays: 180 })).toBe('10 节 · 有效 180 天')
  })
})

describe('产品 API 适配', () => {
  it('两个列表 GET 分别打到 /gym-card-products 与 /lesson-package-products，空筛选项不发参数', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 1, pageSize: 20 })
    const api = createProductsApi({ request } as unknown as ApiClient)
    await api.listGymCardProducts({ page: 2, pageSize: 50, keyword: '期限卡', isActive: false })
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/gym-card-products', params: { page: 2, pageSize: 50, keyword: '期限卡', isActive: false },
    })
    await api.listLessonPackageProducts({ page: 1, pageSize: 20 })
    expect(request).toHaveBeenLastCalledWith({ method: 'GET', url: '/lesson-package-products', params: { page: 1, pageSize: 20 } })
  })

  it('详情 GET 带十进制编号，读取请求透传取消信号', async () => {
    const request = vi.fn().mockResolvedValue(DURATION)
    const api = createProductsApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.getGymCardProduct('12', controller.signal)
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/gym-card-products/12', signal: controller.signal })
    await api.getLessonPackageProduct('21')
    expect(request).toHaveBeenLastCalledWith({ method: 'GET', url: '/lesson-package-products/21', signal: undefined })
  })

  it('创建与修改不带请求编号：POST 打到域根路径，PUT 打到编号路径，请求体就是条款输入', async () => {
    const request = vi.fn().mockResolvedValue(DURATION)
    const api = createProductsApi({ request } as unknown as ApiClient)
    await api.createGymCardProduct({ kind: 'duration', name: '30 天期限卡', price: '399.00', validDays: 30, startPolicy: 'append' })
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/gym-card-products',
      data: { kind: 'duration', name: '30 天期限卡', price: '399.00', validDays: 30, startPolicy: 'append' },
    })
    await api.createLessonPackageProduct({ name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null })
    expect(request).toHaveBeenLastCalledWith({
      method: 'POST', url: '/lesson-package-products',
      data: { name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null },
    })
    await api.updateGymCardProduct('12', { kind: 'visit', name: '30 次入场卡', price: '599.00', totalEntries: 30 })
    expect(request).toHaveBeenLastCalledWith({
      method: 'PUT', url: '/gym-card-products/12',
      data: { kind: 'visit', name: '30 次入场卡', price: '599.00', totalEntries: 30 },
    })
    await api.updateLessonPackageProduct('21', { name: '12 节私教课包', price: '3588.00', lessonCredits: 12, validDays: 365 })
    expect(request).toHaveBeenLastCalledWith({
      method: 'PUT', url: '/lesson-package-products/21',
      data: { name: '12 节私教课包', price: '3588.00', lessonCredits: 12, validDays: 365 },
    })
  })

  it('启停 POST 打到 sale-enabled / gift-enabled 子路径，请求体只有 enabled；赠送开关只有健身房卡域有', async () => {
    const request = vi.fn().mockResolvedValue(DURATION)
    const api = createProductsApi({ request } as unknown as ApiClient)
    await api.setGymCardProductSaleEnabled('12', { enabled: false })
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/gym-card-products/12/sale-enabled', data: { enabled: false } })
    await api.setGymCardProductGiftEnabled('12', { enabled: true })
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/gym-card-products/12/gift-enabled', data: { enabled: true } })
    await api.setLessonPackageProductSaleEnabled('21', { enabled: true })
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/lesson-package-products/21/sale-enabled', data: { enabled: true } })
    expect(api.setGymCardProductGiftEnabled).toBeDefined()
    expect(Object.keys(api)).not.toContain('setLessonPackageProductGiftEnabled')
  })
})

describe('产品列表地址栏', () => {
  it('parseListQuery 读筛选与分页，无效值回落默认，类别回落健身房卡', () => {
    expect(parseListQuery({ keyword: '  期限卡 ', page: '3', pageSize: '100', isActive: 'false', type: 'lesson-package' }))
      .toEqual({ page: 3, pageSize: 100, keyword: '期限卡', isActive: false, type: 'lesson-package' })
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20, keyword: '', isActive: undefined, type: 'gym-card' })
    expect(parseListQuery({ page: '0', pageSize: '33', isActive: 'yes', type: 'cards' }).pageSize).toBe(20)
    expect(parseListQuery({ page: '0' }).page).toBe(1)
    expect(parseListQuery({ isActive: 'false' }).isActive).toBe(false)
    expect(parseListQuery({ keyword: 'a'.repeat(120) }).keyword).toHaveLength(100)
  })

  it('toLocationQuery 默认值不写参数；toListParams 空筛选项不发送；hasListFilters 只认关键词与销售状态', () => {
    expect(toLocationQuery({ page: 1, pageSize: 20, keyword: '', isActive: undefined, type: 'gym-card' })).toEqual({})
    expect(toLocationQuery({ page: 2, pageSize: 50, keyword: '卡', isActive: true, type: 'lesson-package' }))
      .toEqual({ page: '2', pageSize: '50', keyword: '卡', isActive: 'true', type: 'lesson-package' })
    expect(toListParams({ page: 4, pageSize: 20, keyword: '', isActive: undefined, type: 'gym-card' }))
      .toEqual({ page: 4, pageSize: 20, keyword: undefined, isActive: undefined })
    expect(hasListFilters({ page: 2, pageSize: 20, keyword: '', isActive: undefined, type: 'gym-card' })).toBe(false)
    expect(hasListFilters({ page: 2, pageSize: 20, keyword: '卡', isActive: undefined, type: 'gym-card' })).toBe(true)
  })

  it('详情、修改与新建路径都带类别段，新建页用 type 查询参数', () => {
    expect(productDetailPath('gym-card', '12')).toBe('/admin/products/gym-card/12')
    expect(productDetailPath('lesson-package', '21')).toBe('/admin/products/lesson-package/21')
    expect(productEditPath('gym-card', '12')).toBe('/admin/products/gym-card/12/edit')
    expect(productEditPath('lesson-package', '21')).toBe('/admin/products/lesson-package/21/edit')
    expect(productCreatePath('gym-card')).toBe('/admin/products/new')
    expect(productCreatePath('lesson-package')).toBe('/admin/products/new?type=lesson-package')
  })
})
