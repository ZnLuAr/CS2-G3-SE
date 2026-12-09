import { describe, expect, it, vi } from 'vitest'
import { createGiftRulesApi, giftPolicyLabel, giftTermsText, isGiftRulePage, isGiftRuleView, malformedGiftRuleView } from '../../src/features/products/gift-rules/api'
import { ApiError } from '../../src/shared/api/errors'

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
