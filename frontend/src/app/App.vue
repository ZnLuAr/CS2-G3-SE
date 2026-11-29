<template>
  <a class="skip" href="#main-content">跳转到内容</a>
  <template v-if="route.name === 'login'"><RouterView /></template>
  <div
    v-else-if="auth.actor"
    class="app"
    :class="{ 'is-open': menuOpen }"
    @keydown.escape="closeMenu(true)"
  >
    <div class="scrim" aria-hidden="true" @click="closeMenu(true)"></div>
    <AppSidebar />
    <div class="app__main">
      <TopBar
        :title="route.meta.title"
        :role="auth.actor.role"
        :account-id="auth.actor.accountId"
        :menu-open="menuOpen"
        @toggle-menu="toggleMenu"
      />
      <main id="main-content" class="content" tabindex="-1" :aria-labelledby="route.meta.title ? 'page-title' : undefined"><RouterView /></main>
    </div>
  </div>
  <main v-else id="main-content" class="public-content" tabindex="-1"><RouterView /></main>
</template>
<script setup lang="ts">
import { nextTick, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { useAppContext } from './context'
import AppSidebar from '../shared/components/AppSidebar.vue'
import TopBar from './TopBar.vue'

const { auth } = useAppContext()
const route = useRoute()

// 窄屏下侧栏是抽屉：菜单按钮打开，遮罩、Escape 或路由变化关闭。
const menuOpen = ref(false)

watch(() => route.fullPath, () => { menuOpen.value = false })

async function toggleMenu(): Promise<void> {
  if (menuOpen.value) {
    closeMenu(true)
    return
  }
  menuOpen.value = true
  // 焦点进入抽屉，键盘用户不必再经过被遮住的顶栏。
  await nextTick()
  document.querySelector<HTMLElement>('#app-sidebar nav a')?.focus()
}

/** returnFocus：用键盘关闭时把焦点还给菜单按钮。 */
function closeMenu(returnFocus: boolean): void {
  if (!menuOpen.value) return
  menuOpen.value = false
  if (returnFocus) document.getElementById('menu-button')?.focus()
}
</script>
