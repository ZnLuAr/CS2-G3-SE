import { onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRouter, type RouteLocationNormalizedGeneric } from 'vue-router'

/** 路由参数是否真的变了：值统一转成字符串比较（重复参数拼成路径段）；只改 query、hash 的更新不算。 */
function paramsDiffer(to: RouteLocationNormalizedGeneric, from: RouteLocationNormalizedGeneric): boolean {
  const keys = new Set([...Object.keys(from.params), ...Object.keys(to.params)])
  for (const key of keys) {
    const left = from.params[key]
    const right = to.params[key]
    const leftText = Array.isArray(left) ? left.join('/') : left ?? ''
    const rightText = Array.isArray(right) ? right.join('/') : right ?? ''
    if (leftText !== rightText) return true
  }
  return false
}

/**
 * 建档与修改页共用的离开确认：表单有未提交内容（active 为真）时，站内导航先弹确认对话框。
 * 用法：模板里按返回的 confirming 渲染 ConfirmDialog，确认按钮调 resolve(true)，其余关闭路径
 * （Esc、遮罩、「继续填写」）由对话框的 update:open(false) 触发 watch 统一按「不离开」处理。
 * 同一条路由上的参数更新（如 /admin/products/12/edit 换到 /admin/products/34/edit）走同一个确认；
 * 只改 query、hash 的更新直接放行。登录失效回登录页与服务不可用页是全局处理发起的跳转，直接放行。
 * 刷新与关闭标签页（beforeunload）按第二个参数（unload）拦截：表单有未提交内容、提交中、核对中、
 * 结果待核实时为真；空表单且空闲、操作完成后为假。用户已在离开确认里选「放弃」之后、这次导航
 * 结束之前不再拦；导航以失败收场时页面还在，恢复原判定。同一条记录内换记录成功时页面还在，
 * 由页面重置时调用 resetDeparture 恢复。
 */
export function useLeaveGuard(active: Ref<boolean>, unload: Ref<boolean>) {
  const confirming = ref(false)
  let resolver: ((leave: boolean) => void) | null = null
  /** 用户已在离开确认里选「放弃」：这次导航结束（成功离开或失败收场）之前，刷新与关闭标签页不再拦。 */
  const departing = ref(false)
  /** 页面已卸载：卸载后的 resolve(true) 不是用户确认的离开，不置 departing。 */
  let unmounted = false
  const router = useRouter()

  function guard(to: RouteLocationNormalizedGeneric): boolean | Promise<boolean> {
    // 登录失效回登录页与服务不可用页是全局处理发起的跳转，直接放行，也不影响上一次还没回答的请求。
    if (to.name === 'login' || to.name === 'unavailable') return true
    if (!active.value) return true
    // 上一次还没回答的离开请求按「不离开」处理，只保留最新的一次。
    resolve(false)
    confirming.value = true
    return new Promise<boolean>(resolve => { resolver = resolve })
  }

  onBeforeRouteLeave(guard)
  onBeforeRouteUpdate((to, from) => (paramsDiffer(to, from) ? guard(to) : true))

  /** 结束一次离开确认：leave 为 true 表示用户确认放弃内容并离开。 */
  function resolve(leave: boolean): void {
    confirming.value = false
    const pending = resolver
    resolver = null
    if (leave && pending && !unmounted) departing.value = true
    pending?.(leave)
  }

  // 对话框被关闭（Esc、点遮罩、取消按钮）都视为不离开。
  watch(confirming, open => { if (!open) resolve(false) })

  /**
   * 已确认的离开以失败收场而页面还在：结束 departing。导航被中止、被别的导航取代走 afterEach 的
   * 失败上报；导航抛错（守卫或路由组件加载抛出异常）不经过 afterEach，由 router.onError 复位。
   * departing 只在已确认的那次导航在途期间为真，别的导航会先取代它（失败上报已把标记复位），
   * 两处都不必再认目标。
   */
  const removeAfterEach = router.afterEach((_to, _from, failure) => {
    if (!failure || !departing.value) return
    departing.value = false
  })
  const removeOnError = router.onError(() => {
    if (!departing.value) return
    departing.value = false
  })

  /** 刷新或关闭标签页要不要拦：unload 为真且不在已确认离开的导航在途期间。 */
  function needsUnloadGuard(): boolean {
    return !departing.value && unload.value
  }

  /**
   * 页面还在、用户确认过的那次导航已经结束（同一条路由记录内换记录成功，组件实例被复用）：结束 departing，
   * 新记录的内容重新受刷新拦截。由页面在重置时调用。
   */
  function resetDeparture(): void {
    departing.value = false
  }

  /** beforeunload 的监听：需要拦时取消事件并给 returnValue 赋值（Chromium 与 Firefox 的既有写法都要），确认框由浏览器自己显示，页面不加自定义文案。 */
  function handleBeforeUnload(event: BeforeUnloadEvent): void {
    if (!needsUnloadGuard()) return
    event.preventDefault()
    event.returnValue = ''
  }

  onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))

  onBeforeUnmount(() => {
    unmounted = true
    removeAfterEach()
    removeOnError()
    window.removeEventListener('beforeunload', handleBeforeUnload)
    // 组件卸载时还有没回答的确认（导航已提交）：放行，不再阻塞。
    if (resolver) resolve(true)
  })

  return { confirming, resolve, resetDeparture }
}
