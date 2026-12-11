<template>
  <a class="skip" href="#main-content">跳转到内容</a>
  <template v-if="route.name === 'login'"><RouterView /></template>
  <div
    v-else-if="auth.actor"
    class="app"
    :class="{ 'is-open': menuOpen }"
    @keydown="onKeydown"
  >
    <div class="scrim" aria-hidden="true" @click="closeMenu(true)"></div>
    <AppSidebar />
    <!-- 抽屉打开期间主区 inert：鼠标点不到，Tab 也到不了被遮住的菜单按钮、退出按钮和页面控件。Vue 不把 inert 当布尔属性，关闭时传 undefined 才会移除。 -->
    <div class="app__main" :inert="menuOpen || undefined">
      <TopBar
        :title="route.meta.staffTitle && auth.actor?.role !== 'member' ? route.meta.staffTitle : route.meta.title"
        :role="auth.actor.role"
        :account-id="auth.actor.accountId"
        :menu-open="menuOpen"
        @toggle-menu="toggleMenu"
      />
      <!-- 待核实横幅挂在内容区顶部，各业务页都能看到；当前页面自己会接管的记录不重复显示，其余照常 -->
      <main id="main-content" class="content" tabindex="-1" :aria-labelledby="route.meta.title ? 'page-title' : undefined">
        <PendingCommandsBanner :is-handled="record => isHandledOnRoute(route, record)" />
        <RouterView />
      </main>
    </div>
  </div>
  <!-- 没有外壳的页面（身份失效后的服务不可用页、未登录时的 404）：标题只给读屏软件，视觉上由状态卡承担。 -->
  <main v-else id="main-content" class="public-content" tabindex="-1">
    <h1 v-if="route.meta.title" class="sr-only">{{ route.meta.title }}</h1>
    <RouterView />
  </main>
</template>
<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAppContext } from './context'
import { isHandledOnRoute } from './pendingOperations'
import AppSidebar from '../shared/components/AppSidebar.vue'
import PendingCommandsBanner from '../shared/components/PendingCommandsBanner.vue'
import TopBar from './TopBar.vue'

const { auth } = useAppContext()
const route = useRoute()

// 窄屏下侧栏是抽屉：菜单按钮打开，遮罩、Escape 或路由变化关闭。
const menuOpen = ref(false)

// 抽屉打开期间把窗口放大到桌面布局（styles.css 里 1023px 以下才是抽屉）：侧栏常驻、遮罩和菜单按钮都隐藏，
// 主区不能继续 inert，所以进入桌面布局时收起抽屉。
const desktopLayout = window.matchMedia('(min-width: 1024px)')

function onLayoutChange(event: MediaQueryListEvent): void {
  if (event.matches) void closeMenu(false)
}

onMounted(() => desktopLayout.addEventListener('change', onLayoutChange))
onBeforeUnmount(() => desktopLayout.removeEventListener('change', onLayoutChange))

watch(() => route.fullPath, () => { menuOpen.value = false })

async function toggleMenu(): Promise<void> {
  if (menuOpen.value) {
    await closeMenu(true)
    return
  }
  menuOpen.value = true
  // 焦点进入抽屉，键盘用户不必再经过被遮住的顶栏。
  await nextTick()
  document.querySelector<HTMLElement>('#app-sidebar nav a')?.focus()
}

/** returnFocus：用键盘关闭时把焦点还给菜单按钮。 */
async function closeMenu(returnFocus: boolean): Promise<void> {
  if (!menuOpen.value) return
  menuOpen.value = false
  if (!returnFocus) return
  // 等主区的 inert 随 menuOpen 一起移除后再聚焦，否则焦点落不上去。
  await nextTick()
  document.getElementById('menu-button')?.focus()
}

/** Esc 关闭抽屉；抽屉打开期间 Tab 在抽屉内从末尾绕回开头、从开头绕回末尾，中间的步进交给浏览器。有打开的模态对话框时不处理：Esc 由浏览器关闭对话框并把焦点还给打开前的控件，抽屉不动。 */
function onKeydown(event: KeyboardEvent): void {
  // 页面上有打开的模态对话框时，键盘事件交给对话框处理（焦点留在对话框内，Esc 关闭对话框），外壳不再收抽屉。
  if (document.querySelector('dialog[open]')) return
  if (event.key === 'Escape') {
    void closeMenu(true)
    return
  }
  if (event.key !== 'Tab' || !menuOpen.value) return
  const items = Array.from(document.querySelectorAll<HTMLElement>('#app-sidebar a[href]'))
  const first = items[0]
  const last = items[items.length - 1]
  if (!first || !last) return
  const active = document.activeElement
  if (event.shiftKey && active === first) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && active === last) {
    event.preventDefault()
    first.focus()
  }
}
</script>
