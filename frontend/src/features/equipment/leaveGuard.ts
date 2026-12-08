import { onBeforeUnmount, ref, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'

/**
 * 表单页的离开确认：dirty 为真（表单有未提交内容且处于可编辑态）时，离开先弹确认对话框，
 * 由调用方用 ConfirmDialog 展示（标题「放弃已填写的内容？」，正文取 message，「放弃」为 danger）。
 * 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次；页面卸载时直接放行。
 */
export function useLeaveGuard(dirty: MaybeRefOrGetter<boolean>, message: string) {
  const confirming = ref(false)
  let leaveResolver: ((leave: boolean) => void) | null = null

  onBeforeRouteLeave(() => {
    if (!toValue(dirty)) return true
    // 上一次还没回答的离开请求按「继续填写」处理，只保留最新的一次。
    resolveLeave(false)
    confirming.value = true
    return new Promise<boolean>(resolve => { leaveResolver = resolve })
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
