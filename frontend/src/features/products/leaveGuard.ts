import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'

/**
 * 建档与修改页共用的离开确认：表单有未提交内容（active 为真）时，站内导航先弹确认对话框。
 * 用法：模板里按返回的 confirming 渲染 ConfirmDialog，确认按钮调 resolve(true)，其余关闭路径
 * （Esc、遮罩、「继续填写」）由对话框的 update:open(false) 触发 watch 统一按「不离开」处理。
 */
export function useLeaveGuard(active: Ref<boolean>) {
  const confirming = ref(false)
  let resolver: ((leave: boolean) => void) | null = null

  onBeforeRouteLeave(() => {
    if (!active.value) return true
    // 上一次还没回答的离开请求按「不离开」处理，只保留最新的一次。
    resolve(false)
    confirming.value = true
    return new Promise<boolean>(resolve => { resolver = resolve })
  })

  /** 结束一次离开确认：leave 为 true 表示用户确认放弃内容并离开。 */
  function resolve(leave: boolean): void {
    confirming.value = false
    const pending = resolver
    resolver = null
    pending?.(leave)
  }

  // 对话框被关闭（Esc、点遮罩、取消按钮）都视为不离开。
  watch(confirming, open => { if (!open) resolve(false) })
  // 组件卸载时还有没回答的确认（导航已提交）：放行，不再阻塞。
  onBeforeUnmount(() => { if (resolver) resolve(true) })

  return { confirming, resolve }
}
