import { afterEach, describe, expect, it, vi } from 'vitest'
import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import { createGiftRulesApi, giftPolicyLabel, giftTermsText, isGiftRulePage, isGiftRuleView, malformedGiftRuleView, useProductDirectory } from '../../src/features/products/gift-rules/api'
import { productsApiKey, type DurationGymCardProductView, type LessonPackageProductView } from '../../src/features/products/api'
import { appContextKey } from '../../src/app/context'
import { ApiError } from '../../src/shared/api/errors'
import type { Actor, Page } from '../../src/shared/api/types'

const TS = '2026-12-01T02:00:00Z'

const RULE = {
  id: '31', triggerProductId: '21', rewardGymCardProductId: '12',
  rewardQuantity: 1, activationPolicy: 'immediate', version: 1, isActive: true,
  createdAt: TS, updatedAt: TS,
}

describe('赠卡规则 API 与形状守卫', () => {
  it('isGiftRuleView：合同形状通过；编号、数量、策略或时间字段不对都拒绝', () => {
    expect(isGiftRuleView(RULE)).toBe(true)
    expect(isGiftRuleView(null)).toBe(false)
    expect(isGiftRuleView({})).toBe(false)
    expect(isGiftRuleView({ ...RULE, id: 31 })).toBe(false)
    expect(isGiftRuleView({ ...RULE, triggerProductId: '0' })).toBe(false)
    expect(isGiftRuleView({ ...RULE, rewardQuantity: 0 })).toBe(false)
    expect(isGiftRuleView({ ...RULE, activationPolicy: 'later' })).toBe(false)
    expect(isGiftRuleView({ ...RULE, version: '1' })).toBe(false)
    expect(isGiftRuleView({ ...RULE, isActive: 'true' })).toBe(false)
    expect(isGiftRuleView({ ...RULE, createdAt: 123 })).toBe(false)
  })

  it('isGiftRulePage：分页字段与逐条元素都过守卫才通过', () => {
    expect(isGiftRulePage({ items: [RULE], total: 1, page: 1, pageSize: 20 })).toBe(true)
    expect(isGiftRulePage({ items: [], total: 0, page: 1, pageSize: 20 })).toBe(true)
    expect(isGiftRulePage({ items: [RULE], total: 1.5, page: 1, pageSize: 20 })).toBe(false)
    expect(isGiftRulePage({ items: [{ ...RULE, id: 'x' }], total: 1, page: 1, pageSize: 20 })).toBe(false)
    expect(isGiftRulePage({ items: [RULE], total: 1, page: 0, pageSize: 20 })).toBe(false)
  })

  it('malformedGiftRuleView：2xx 响应体形状不对时按结果未知处理，带 502 与继续动作', () => {
    const error = malformedGiftRuleView()
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(502)
    expect(error.payload.message).toBe('服务返回的赠卡规则资料格式不正确。')
    expect(error.payload.action).toBe('continue')
  })

  it('createGiftRulesApi：五个方法映射到对应的路径、方法与请求体', async () => {
    const request = vi.fn().mockResolvedValue(RULE)
    const api = createGiftRulesApi({ request } as never)
    const signal = new AbortController().signal

    await api.listGiftRules({ page: 2, pageSize: 50, triggerProductId: '21', isActive: true }, signal)
    expect(request).toHaveBeenLastCalledWith({ method: 'GET', url: '/gift-rules', params: { page: 2, pageSize: 50, triggerProductId: '21', isActive: true }, signal })

    await api.getGiftRule('31', signal)
    expect(request).toHaveBeenLastCalledWith({ method: 'GET', url: '/gift-rules/31', signal })

    await api.createGiftRule({ triggerProductId: '21', rewardGymCardProductId: '12', rewardQuantity: 1, activationPolicy: 'immediate' })
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/gift-rules', data: { triggerProductId: '21', rewardGymCardProductId: '12', rewardQuantity: 1, activationPolicy: 'immediate' } })

    await api.replaceGiftRule('31', { rewardGymCardProductId: '13', rewardQuantity: 3, activationPolicy: 'append' })
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/gift-rules/31/replace', data: { rewardGymCardProductId: '13', rewardQuantity: 3, activationPolicy: 'append' } })

    await api.setGiftRuleActive('31', false)
    expect(request).toHaveBeenLastCalledWith({ method: 'POST', url: '/gift-rules/31/active', data: { active: false } })
  })

  it('激活策略与奖励条款的页面文案', () => {
    expect(giftPolicyLabel('immediate')).toBe('立即生效')
    expect(giftPolicyLabel('append')).toBe('顺序接续')
    expect(giftTermsText({ rewardQuantity: 3, activationPolicy: 'append' })).toBe('3 张 · 顺序接续')
    expect(giftTermsText({ rewardQuantity: 1, activationPolicy: 'immediate' })).toBe('1 张 · 立即生效')
  })
})

describe('产品目录 useProductDirectory（模拟响应）', () => {
  enableAutoUnmount(afterEach)

  const ADMIN: Actor = { accountId: '4', role: 'admin', memberId: null, coachId: null }
  const DURATION: DurationGymCardProductView = {
    kind: 'duration', id: '12', name: '30 天期限卡', price: '399.00', validDays: 30,
    startPolicy: 'immediate', isSaleEnabled: true, isGiftEnabled: true, createdAt: TS, updatedAt: TS,
  }
  const PACKAGE: LessonPackageProductView = {
    id: '21', name: '10 节私教课包', price: '2999.00', lessonCredits: 10, validDays: null,
    isSaleEnabled: true, createdAt: TS, updatedAt: TS,
  }

  it('目录的查询键独立于产品列表页：列表页键下已有分页缓存时，目录发出自己的请求并按两类产品视图建映射', async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    // 先模拟产品列表页（第 1 页、每页 100 条、无筛选）写入的一条缓存：那个键上挂着返回分页对象的查询函数。
    const listKey = ['products', '4', 'gym-card', 'list', { page: 1, pageSize: 100 }]
    const listPage: Page<DurationGymCardProductView> = { items: [DURATION], total: 1, page: 1, pageSize: 100 }
    queryClient.setQueryData(listKey, listPage)
    const listGymCardProducts = vi.fn().mockResolvedValue({ items: [DURATION], total: 1, page: 1, pageSize: 100 })
    const listLessonPackageProducts = vi.fn().mockResolvedValue({ items: [PACKAGE], total: 1, page: 1, pageSize: 100 })
    let directory!: ReturnType<typeof useProductDirectory>
    mount(defineComponent({
      setup() {
        directory = useProductDirectory()
        return () => h('div')
      },
    }), {
      global: {
        plugins: [[VueQueryPlugin, { queryClient }]],
        provide: {
          [productsApiKey as symbol]: { listGymCardProducts, listLessonPackageProducts } as unknown as never,
          [appContextKey as symbol]: { auth: { actor: ADMIN }, fatalMessage: { value: null } },
        },
      },
    })
    await flushPromises()
    await flushPromises()
    // 目录没有被列表页的分页缓存喂到：发出自己的两类产品请求，各自键下读到的是数组而不是分页对象。
    expect(listGymCardProducts).toHaveBeenCalledWith({ page: 1, pageSize: 100 }, expect.anything())
    expect(listLessonPackageProducts).toHaveBeenCalledWith({ page: 1, pageSize: 100 }, expect.anything())
    expect(queryClient.getQueryData(['products', '4', 'gym-card', 'directory'])).toEqual([DURATION])
    expect(queryClient.getQueryData(['products', '4', 'lesson-package', 'directory'])).toEqual([PACKAGE])
    expect(directory.failed.value).toBe(false)
    expect(directory.products.value.size).toBe(2)
    // 映射里的视图经查询的响应式包装：按内容比对，两类产品各就其位。
    expect(directory.products.value.get('12')).toEqual(DURATION)
    expect(directory.products.value.get('21')).toEqual(PACKAGE)
    // 列表页键下的缓存没有被目录改写。
    expect(queryClient.getQueryData(listKey)).toEqual(listPage)
  })
})
