import { onBeforeUnmount, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, type RouteLocationNormalizedGeneric } from 'vue-router'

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
 * 表单页的离开确认：dirty 为真（表单有未提交内容且处于可编辑态）时，离开先弹确认对话框，
 * 由调用方用 ConfirmDialog 展示（标题「放弃已填写的内容？」，正文取 message，「放弃」为 danger）。
 * 同一条路由记录上的参数更新（如浏览器后退到同一路由的另一条记录）走同一个确认；
 * 只改 query、hash 的更新直接放行。两个路由守卫要在路由组件自己的 setup 里调用才生效，放在子组件里不生效。
 * 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次；
 * 页面卸载时直接放行。登录失效回登录页与服务不可用页是全局跳转，不经过确认。
 */
export function useLeaveGuard(dirty: MaybeRefOrGetter<boolean>, message: string) {
  const confirming = ref(false)
  let leaveResolver: ((leave: boolean) => void) | null = null

  function guard(to: RouteLocationNormalizedGeneric): boolean | Promise<boolean> {
    // 登录失效回登录页与服务不可用页是全局处理发起的跳转，直接放行，也不影响上一次还没回答的请求。
    if (to.name === 'login' || to.name === 'unavailable') return true
    if (!toValue(dirty)) return true
    // 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次。
    resolveLeave(false)
    confirming.value = true
    return new Promise<boolean>(resolve => { leaveResolver = resolve })
  }

  onBeforeRouteLeave(guard)
  onBeforeRouteUpdate((to, from) => (paramsDiffer(to, from) ? guard(to) : true))

  function resolveLeave(leave: boolean): void {
    confirming.value = false
    const resolve = leaveResolver
    leaveResolver = null
    resolve?.(leave)
  }

  // 对话框被关闭（Esc、点遮罩、「继续填写」）都视为不离开。
  watch(confirming, open => { if (!open) resolveLeave(false) })
  onBeforeUnmount(() => { if (leaveResolver) resolveLeave(true) })

  return { confirming, resolveLeave, message }
}
