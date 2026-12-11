<template>
  <li class="notice-item" :class="{ 'notice-item--read': notification.readAt !== null }">
    <!-- 头部固定 8px 圆点列：已读行渲染视觉隐藏的占位圆点，标题左缘与未读行对齐，读屏软件不受影响（圆点 aria-hidden） -->
    <div class="notice-item__head">
      <span class="notice-item__dot" :class="{ 'notice-item__dot--placeholder': notification.readAt !== null }" aria-hidden="true"></span>
      <div class="notice-item__headtext">
        <span class="notice-item__title">{{ notification.title }}</span>
        <span v-if="badge" class="badge" :class="badge.class">{{ badge.label }}</span>
      </div>
    </div>
    <p class="notice-item__body">{{ notification.body }}</p>
    <div class="notice-item__meta">
      <span class="num">{{ formatDateTime(notification.createdAt) }}</span>
      <!-- 关联入口按种类进入我的预约或我的候补；没有关联课次（课次已被删除）时只给说明文字。 -->
      <RouterLink v-if="link" class="notice-item__link" :to="link.to">{{ link.label }}</RouterLink>
      <span v-else-if="notification.sessionId === null">关联课次已不存在。</span>
      <button
        v-if="notification.readAt === null"
        type="button"
        class="btn btn-quiet"
        :disabled="isPending"
        @click="markRead"
      >{{ isPending ? '正在标记…' : '标为已读' }}</button>
    </div>
    <NoticeBar v-if="inline" :variant="inline.variant">{{ inline.message }}</NoticeBar>
  </li>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink } from 'vue-router'
import { useMutation, useQueryClient } from '@tanstack/vue-query'
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import { formatDateTime } from '../../../shared/format'
import { ApiError, isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'
import { useNotificationApi, type NotificationView } from '../api'

/**
 * 单条通知：未读条目加粗并前置青柠圆点，已读弱化；「标为已读」的 mutation 在组件内部，
 * 错误提示天然落在行内（行内提示保持未读态、可重试），成功后使通知域查询失效、由列表重取呈现。
 * 已读是幂等的自然操作，不做乐观更新，也不登记待核实记录：结果未知（网络 / 5xx / verify）时
 * 直接刷新列表，该条已读即收场，仍为未读则用户可再点；结果未知或明确失败时的行内提示（警告与错误两种）在这条通知显示为已读后清掉。
 */
const props = defineProps<{ notification: NotificationView; owner: string }>()

const api = useNotificationApi()
const queryClient = useQueryClient()
const inline = ref<{ variant: 'err' | 'warn'; message: string } | null>(null)

// 「全部」页签下同一个键的行保留组件实例：列表重取后这条通知显示为已读时，上一轮的行内提示（警告与错误两种）不再成立，
// 在这里清掉；仍是未读则不动，提示留着，用户可以再点。
watch(() => props.notification.readAt, (value) => {
  if (value !== null) inline.value = null
})

const { mutate, isPending } = useMutation({
  mutationFn: () => api.markRead(props.notification.id),
  onSuccess: () => {
    void queryClient.invalidateQueries({ queryKey: ['notifications', props.owner] })
  },
  onError: (error) => {
    if (isUnknownOutcome(error)) {
      // 结果未知：不重发命令，先刷新列表；重取后仍为未读可再点（重复标记安全）。
      void queryClient.invalidateQueries({ queryKey: ['notifications', props.owner] })
      inline.value = { variant: 'warn', message: '标记结果未确认，已刷新列表；若仍显示未读，请再试一次。' }
      return
    }
    if (error instanceof ApiError && error.status === 404) {
      // 通知不存在或属于他人：该条可能已被系统处理，刷新列表拿事实。
      void queryClient.invalidateQueries({ queryKey: ['notifications', props.owner] })
      inline.value = { variant: 'err', message: '这条通知不存在，或当前账号无法查看。' }
      return
    }
    inline.value = { variant: 'err', message: loadFailureMessage(error) }
  },
})

function markRead(): void {
  inline.value = null
  mutate()
}

const badge = computed(() => {
  if (props.notification.kind === 'waitlist_promoted') return { label: '候补递补', class: 'badge-ok' }
  if (props.notification.kind === 'waitlist_closed') return { label: '候补关闭', class: 'badge-muted' }
  // 后端合同只发上面两种；未知种类防御性降级为通用徽标，不给关联入口。
  return { label: '通知', class: 'badge-muted' }
})

const link = computed(() => {
  if (props.notification.sessionId === null) return null
  if (props.notification.kind === 'waitlist_promoted') return { to: '/bookings', label: '查看我的预约' }
  if (props.notification.kind === 'waitlist_closed') return { to: '/waitlist', label: '查看我的候补' }
  return null
})
</script>
