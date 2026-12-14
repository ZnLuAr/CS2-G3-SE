import { onBeforeUnmount, onMounted, toValue, type MaybeRefOrGetter } from 'vue'

/**
 * 器械表单页的整页刷新拦截：dirty 为真（与传给离开确认的判定相同）时取消 beforeunload 事件并给
 * returnValue 赋值（Chromium 与 Firefox 的既有写法都要），确认框由浏览器显示，页面不加自定义文案。
 * 挂载时监听、卸载时移除。
 */
export function useBeforeUnloadGuard(dirty: MaybeRefOrGetter<boolean>): void {
  function handleBeforeUnload(event: BeforeUnloadEvent): void {
    if (!toValue(dirty)) return
    event.preventDefault()
    event.returnValue = ''
  }

  onMounted(() => window.addEventListener('beforeunload', handleBeforeUnload))
  onBeforeUnmount(() => window.removeEventListener('beforeunload', handleBeforeUnload))
}
