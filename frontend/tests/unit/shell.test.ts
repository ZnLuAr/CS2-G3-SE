import { describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppSidebar from '../../src/shared/components/AppSidebar.vue'
import FeaturePage from '../../src/shared/components/FeaturePage.vue'
import NotImplementedState from '../../src/shared/components/NotImplementedState.vue'
import { appContextKey } from '../../src/app/context'
import { featureRoutes } from '../../src/features/routes'
import type { Actor } from '../../src/shared/api/types'
import type { AuthStore } from '../../src/features/auth/store'

function contextFor(actor: Actor | null) {
  return { [appContextKey as symbol]: { auth: { actor } as unknown as AuthStore, fatalMessage: ref<string | null>(null) } }
}

const routes = featureRoutes.map(({ path }) => ({ path, component: { template: '<div />' } }))

async function mountSidebar(path: string, actor: Actor | null) {
  const router = createRouter({ history: createMemoryHistory(), routes })
  router.push(path)
  await router.isReady()
  const wrapper = mount(AppSidebar, { global: { plugins: [router], provide: contextFor(actor) } })
  await flushPromises()
  return { wrapper, router }
}

describe('侧栏与占位页', () => {
  it('按角色分组渲染入口：当前页高亮，未实现的入口只变暗且仍可点击', async () => {
    const actor: Actor = { accountId: '1', role: 'receptionist', memberId: null, coachId: null }
    const { wrapper, router } = await mountSidebar('/front/members/12/edit', actor)
    expect(wrapper.findAll('h2').map(heading => heading.text())).toEqual(['会员', '销售与收款', '入场与预约', '公共'])
    const links = wrapper.findAll('nav a')
    expect(links).toHaveLength(9)
    const members = links[0]!
    expect(members.text()).toBe('会员资料')
    expect(members.attributes('aria-current')).toBe('page')
    // 本提交里会员列表页还没有接入，当前入口同样只变暗，但仍高亮。
    expect(members.classes()).toContain('todo')
    const sales = links[1]!
    expect(sales.text()).toBe('销售办理')
    expect(sales.classes()).toContain('todo')
    expect(sales.attributes('aria-current')).toBeUndefined()
    await sales.trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/front/sales')
  })

  it('没有身份时不渲染菜单', async () => {
    const { wrapper } = await mountSidebar('/front/members', null)
    expect(wrapper.findAll('nav a')).toHaveLength(0)
  })

  it('未实现的功能页显示“相关功能未实现”、路由说明和返回首页链接', async () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/front/sales', component: FeaturePage, meta: { title: '销售办理', description: '办理健身卡与私教课包销售。', roles: ['receptionist'] } }] })
    router.push('/front/sales')
    await router.isReady()
    const wrapper = mount(FeaturePage, { global: { plugins: [router] } })
    expect(wrapper.text()).toContain('相关功能未实现')
    expect(wrapper.text()).toContain('办理健身卡与私教课包销售。')
    expect(wrapper.get('a').text()).toBe('返回首页')
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.find('[role="status"]').exists()).toBe(false)
  })

  it('占位组件没有说明时只显示标题', () => {
    const router = createRouter({ history: createMemoryHistory(), routes: [{ path: '/', component: { template: '<div />' } }] })
    const wrapper = mount(NotImplementedState, { global: { plugins: [router] } })
    expect(wrapper.get('h2').text()).toBe('相关功能未实现')
    expect(wrapper.find('p').exists()).toBe(false)
  })
})
