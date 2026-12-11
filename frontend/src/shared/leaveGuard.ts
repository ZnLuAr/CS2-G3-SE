import { onBeforeUnmount, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, type RouteLocationNormalizedGeneric } from 'vue-router'

/** 路由参数是否真的变了：每个参数值规范成字符串数组，先比个数再逐项比较；只改 query、hash 的更新不算。 */
function paramsDiffer(to: RouteLocationNormalizedGeneric, from: RouteLocationNormalizedGeneric): boolean {
  const keys = new Set([...Object.keys(from.params), ...Object.keys(to.params)])
  for (const key of keys) {
    const left = paramSegments(from.params[key])
    const right = paramSegments(to.params[key])
    if (left.length !== right.length) return true
    for (let index = 0; index < left.length; index += 1) {
      if (left[index] !== right[index]) return true
    }
  }
  return false
}

/** 单个路由参数值规范成字符串数组：重复参数逐项转字符串，单个值转成一项，缺失（null 或 undefined）是空数组。 */
function paramSegments(value: unknown): string[] {
  if (value == null) return []
  return Array.isArray(value) ? value.map(item => String(item)) : [String(value)]
}

/**
 * 表单页的离开确认：dirty 为真（表单有未提交内容且处于可编辑态）时，离开先弹确认对话框，
 * 由调用方用 ConfirmDialog 展示（标题「放弃已填写的内容？」，正文取 message，「放弃」为 danger）。
 * 同一条路由记录上的参数更新（如浏览器后退到同一路由的另一条记录）走同一个确认；
 * 只改 query、hash 的更新直接放行，同样把上一次还没回答的请求按「继续填写」收场。两个路由守卫要在路由组件自己的 setup 里调用才生效，放在子组件里不生效。
 * 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次；
 * 表单变干净后的放行也把上一次没回答的请求按「继续填写」收场，对话框不留到放行后的页面上；
 * 页面卸载时直接放行。登录失效回登录页与服务不可用页是全局跳转，不经过确认。
 */
export function useLeaveGuard(dirty: MaybeRefOrGetter<boolean>, message: string) {
  const confirming = ref(false)
  let leaveResolver: ((leave: boolean) => void) | null = null

  function guard(to: RouteLocationNormalizedGeneric): boolean | Promise<boolean> {
    // 登录失效回登录页与服务不可用页是全局处理发起的跳转，直接放行，也不影响上一次还没回答的请求。
    if (to.name === 'login' || to.name === 'unavailable') return true
    // 表单已经干净时直接放行；上一次还在等确认的请求按「继续填写」收场，对话框不留在放行后的页面上。
    if (!toValue(dirty)) { resolveLeave(false); return true }
    // 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次。
    resolveLeave(false)
    confirming.value = true
    return new Promise<boolean>(resolve => { leaveResolver = resolve })
  }

  onBeforeRouteLeave(guard)
  onBeforeRouteUpdate((to, from) => {
    if (paramsDiffer(to, from)) return guard(to)
    // 只改 query、hash 的更新直接放行；上一次还在等确认的请求同样按「继续填写」收场，对话框不留到放行后的页面上。
    resolveLeave(false)
    return true
  })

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
