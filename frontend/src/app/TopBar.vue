<template>
  <header class="topbar">
    <button
      id="menu-button"
      class="menu-btn"
      type="button"
      aria-controls="app-sidebar"
      :aria-expanded="menuOpen"
      @click="$emit('toggle-menu')"
    >
      <svg width="20" height="20" viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14M3 10h14M3 15h14" stroke="currentColor" stroke-width="2" stroke-linecap="round" /></svg>
      <span class="sr-only">打开菜单</span>
    </button>
    <h1 v-if="title" id="page-title">{{ title }}</h1>
    <span v-else class="topbar-name">健身房管理</span>
    <div class="who">
      <!-- 会员的未读通知入口：数字来自未读数轮询（30 秒），加载中、从未取到过未读数或 0 条时只显示文字；轮询失败保留上次数值。 -->
      <RouterLink v-if="role === 'member'" class="topbar-notify" to="/notifications">
        通知<span v-if="unreadCount !== null && unreadCount > 0" class="plate num topbar-notify__count">{{ unreadCount }}</span>
      </RouterLink>
      <span class="role">{{ roleLabels[role] }}</span>
      <span class="acct">账号 <span class="num">{{ accountId }}</span></span>
      <button type="button" class="btn btn-secondary" :disabled="loggingOut" @click="logout">退出登录</button>
    </div>
  </header>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { RouterLink, useRouter } from 'vue-router'
import { ApiError } from '../shared/api/errors'
import type { Role } from '../shared/api/types'
import { roleLabels } from '../shared/navigation'
import { useUnreadCount } from '../features/notifications/useUnread'
import { useAppContext } from './context'

defineProps<{ title?: string; role: Role; accountId: string; menuOpen: boolean }>()
defineEmits<{ 'toggle-menu': [] }>()

const { auth } = useAppContext()
const { unreadCount } = useUnreadCount()
const router = useRouter()
const loggingOut = ref(false)

/** 退出登录后回登录页；后端要求前端直接退出（action === 'exit'）时不跳转，由身份失效流程处理。 */
async function logout(): Promise<void> {
  loggingOut.value = true
  let showLogin = true
  try { await auth.logout() } catch (error) {
    showLogin = !(error instanceof ApiError && error.payload.action === 'exit')
  } finally {
    loggingOut.value = false
    if (showLogin) await router.replace({ name: 'login' })
  }
}
</script>
