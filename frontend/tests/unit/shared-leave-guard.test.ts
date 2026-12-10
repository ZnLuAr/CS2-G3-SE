import { beforeAll, describe, expect, it } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { defineComponent, ref, type Ref } from 'vue'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import ConfirmDialog from '../../src/shared/components/ConfirmDialog.vue'
import { useLeaveGuard } from '../../src/shared/leaveGuard'

// jsdom 没有实现 <dialog> 的 showModal / close：打桩让 showModal 加 open 属性、close 去掉并派发 close 事件，和浏览器一致。
beforeAll(() => {
  HTMLDialogElement.prototype.showModal = function (this: HTMLDialogElement) { this.setAttribute('open', '') }
  HTMLDialogElement.prototype.close = function (this: HTMLDialogElement) {
    this.removeAttribute('open')
    this.dispatchEvent(new Event('close'))
  }
})

const MESSAGE = '内容还没有保存，返回后需要重新填写。'

interface Harness {
  root: VueWrapper
  host: VueWrapper
  router: Router
  dirty: Ref<boolean>
  guard: ReturnType<typeof useLeaveGuard>
}

// 在真实的路由实例里挂一个使用离开确认的表单页替身：dirty 由用例控制，
// 确认对话框按 useLeaveGuard 注释里的约定接在 confirming 上（「放弃」发 confirm，「关闭」走 v-model 置假）。
async function mountGuarded(url = '/admin/things/7/edit'): Promise<Harness> {
  const dirty = ref(false)
  let guard: ReturnType<typeof useLeaveGuard>
  const GuardedForm = defineComponent({
    components: { ConfirmDialog },
    setup() {
      guard = useLeaveGuard(dirty, MESSAGE)
      return { confirming: guard.confirming, resolveLeave: guard.resolveLeave }
    },
    template: '<ConfirmDialog v-model:open="confirming" title="放弃已填写的内容？" message="内容还没有保存，返回后需要重新填写。" confirm-label="放弃" cancel-label="继续填写" danger @confirm="resolveLeave(true)" />',
  })
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/admin/things/:id/edit', component: GuardedForm },
      // 带重复参数的路由：同一条记录上 a%2Fb（一段）与 a/b（两段）用来测参数比较。
      { path: '/repeat/:chunks*', component: GuardedForm },
      { path: '/admin/things/:id', component: { template: '<div>详情 {{ $route.params.id }}</div>' } },
      { path: '/admin/things', component: { template: '<div>列表</div>' } },
      { path: '/login', name: 'login', component: { template: '<div>登录</div>' } },
      { path: '/unavailable', name: 'unavailable', component: { template: '<div>服务不可用</div>' } },
    ],
  })
  router.push(url)
  await router.isReady()
  const root = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
  await flushPromises()
  return { root, host: root.findComponent(GuardedForm), router, dirty, guard: guard! }
}

async function confirmDialog(host: VueWrapper, label: string): Promise<void> {
  await host.get('dialog').findAll('button').find(button => button.text() === label)!.trigger('click')
}

describe('离开确认（useLeaveGuard）', () => {
  it('dirty 为假时离开直接放行，不弹对话框', async () => {
    const { host, router } = await mountGuarded()
    await router.push('/admin/things')
    expect(router.currentRoute.value.path).toBe('/admin/things')
    expect(host.get('dialog').attributes('open')).toBeUndefined()
  })

  it('dirty 为真时导航挂起、对话框打开；点「放弃」才离开到目标页', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const staying = router.push('/admin/things')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    expect(guard.confirming.value).toBe(true)
    const dialog = host.get('dialog')
    expect(dialog.attributes('open')).toBeDefined()
    expect(dialog.get('.dialog__title').text()).toBe('放弃已填写的内容？')
    expect(dialog.get('.dialog__message').text()).toBe(MESSAGE)
    await confirmDialog(host, '放弃')
    await staying
    expect(router.currentRoute.value.path).toBe('/admin/things')
  })

  it('调 resolveLeave(false) 则留在原页，confirming 复位', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const staying = router.push('/admin/things')
    await flushPromises()
    expect(guard.confirming.value).toBe(true)
    guard.resolveLeave(false)
    await staying
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    expect(guard.confirming.value).toBe(false)
    expect(host.get('dialog').attributes('open')).toBeUndefined()
  })

  it('点「继续填写」把对话框关掉（confirming 变假）则留在原页', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const staying = router.push('/admin/things')
    await flushPromises()
    await confirmDialog(host, '继续填写')
    await staying
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    expect(guard.confirming.value).toBe(false)
  })

  it('Esc 关闭对话框（发 close 事件）同样视为继续填写，留在原页', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const staying = router.push('/admin/things')
    await flushPromises()
    host.get('dialog').element.dispatchEvent(new Event('close'))
    await staying
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    expect(guard.confirming.value).toBe(false)
  })

  it('dirty 为真时离开到登录页（登录失效的全局跳转）直接放行，confirming 保持假', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    await router.push({ name: 'login' })
    expect(router.currentRoute.value.name).toBe('login')
    expect(guard.confirming.value).toBe(false)
    expect(host.get('dialog').attributes('open')).toBeUndefined()
  })

  it('dirty 为真时离开到服务不可用页（全局跳转）直接放行，confirming 保持假', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    await router.push({ name: 'unavailable' })
    expect(router.currentRoute.value.name).toBe('unavailable')
    expect(guard.confirming.value).toBe(false)
    expect(host.get('dialog').attributes('open')).toBeUndefined()
  })

  it('同一条路由只改 query 的更新直接放行，不弹确认', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    await router.push('/admin/things/7/edit?tab=basic')
    await flushPromises()
    expect(router.currentRoute.value.fullPath).toBe('/admin/things/7/edit?tab=basic')
    expect(guard.confirming.value).toBe(false)
    expect(host.get('dialog').attributes('open')).toBeUndefined()
  })

  it('同一条路由的路径参数变了要走确认；放弃后才切到另一条记录', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const updating = router.push('/admin/things/8/edit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    expect(guard.confirming.value).toBe(true)
    await confirmDialog(host, '放弃')
    await updating
    expect(router.currentRoute.value.path).toBe('/admin/things/8/edit')
    expect(guard.confirming.value).toBe(false)
  })

  it('组件卸载时未回答的离开请求按放行结束', async () => {
    const { root, router, dirty } = await mountGuarded()
    // 再挂一个只注册同一路由的空 app 作锚：router 从最后一个 app 卸载时会整体重置（currentRoute 复位到初始位置），
    // 会把挂起的导航一并取消；这里只验证组件级的约定，不触发 router 的整体重置。
    const anchor = mount({ template: '<div />' }, { global: { plugins: [router] } })
    dirty.value = true
    const leaving = router.push('/admin/things')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    root.unmount()
    await leaving
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things')
    anchor.unmount()
  })

  it('上一次未回答的请求被新请求取代时按「继续填写」收场，只保留最新的一次', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const first = router.push('/admin/things')
    await flushPromises()
    expect(guard.confirming.value).toBe(true)
    // 第一次还没回答就发起第二次离开（切到另一条记录）：第一次按「继续填写」取消。
    const second = router.push('/admin/things/8/edit')
    await flushPromises()
    await first
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    // 第二次仍在确认中；点「放弃」后离开到第二条导航的目标。
    expect(guard.confirming.value).toBe(true)
    await confirmDialog(host, '放弃')
    await second
    expect(router.currentRoute.value.path).toBe('/admin/things/8/edit')
  })

  it('表单变干净后的放行把上一次没回答的请求按「继续填写」收场', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const first = router.push('/admin/things/8/edit')
    await flushPromises()
    expect(guard.confirming.value).toBe(true)
    dirty.value = false
    // 第二次是同一条路由的参数更新：组件不卸载，若放行前不了结上一次请求，对话框会留到新记录上。
    await router.push('/admin/things/9/edit')
    expect(router.currentRoute.value.path).toBe('/admin/things/9/edit')
    expect(guard.confirming.value).toBe(false)
    expect(host.get('dialog').attributes('open')).toBeUndefined()
    await first
  })

  it('参数导航等待确认时表单变干净，随后的只改 query 的更新直接放行，并把等待确认的请求按「继续填写」收场', async () => {
    const { host, router, dirty, guard } = await mountGuarded()
    dirty.value = true
    const first = router.push('/admin/things/8/edit')
    await flushPromises()
    expect(router.currentRoute.value.path).toBe('/admin/things/7/edit')
    expect(guard.confirming.value).toBe(true)
    dirty.value = false
    // 只改 query 的更新复用同一个组件：若放行前不了结上一次请求，对话框会留到放行后的页面上，第一次导航的 promise 也一直挂着。
    await router.push('/admin/things/7/edit?tab=basic')
    expect(guard.confirming.value).toBe(false)
    expect(host.get('dialog').attributes('open')).toBeUndefined()
    // 第一次导航按「继续填写」了结：没有切到另一条记录，地址是原记录加新的 query。
    await first
    expect(router.currentRoute.value.fullPath).toBe('/admin/things/7/edit?tab=basic')
    expect(router.currentRoute.value.params.id).toBe('7')
  })

  it('重复参数先比个数再逐项比较：/repeat/a%2Fb 与 /repeat/a/b 是不同参数，要走确认', async () => {
    // a%2Fb 解码后是一段参数 ['a/b']，a/b 是两段 ['a', 'b']：拼成路径比较会误判成相同而直接放行。
    const { host, router, dirty, guard } = await mountGuarded('/repeat/a%2Fb')
    dirty.value = true
    const moving = router.push('/repeat/a/b')
    await flushPromises()
    expect(router.currentRoute.value.params.chunks).toEqual(['a/b'])
    expect(guard.confirming.value).toBe(true)
    expect(host.get('dialog').attributes('open')).toBeDefined()
    guard.resolveLeave(false)
    await moving
    expect(router.currentRoute.value.params.chunks).toEqual(['a/b'])
  })
})
