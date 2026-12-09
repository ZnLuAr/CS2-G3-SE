<template>
  <div class="page">
    <!-- 「没有找到这个课次」时状态卡自己带返回动作，顶部链接让位，避免同一页面出现两个同名链接 -->
    <RouterLink v-if="!notFound" class="back" :to="backLink.to">{{ backLink.label }}</RouterLink>

    <ErrorState v-if="notFound" title="没有找到这个课次" :message="notFoundMessage">
      <template #actions>
        <RouterLink class="btn btn-secondary" :to="backLink.to">{{ backLink.label }}</RouterLink>
      </template>
    </ErrorState>
    <LoadingState v-else-if="isPending" message="正在加载课次详情…" />
    <!-- 还没有任何资料（首次加载）就失败：用替换式的错误态 -->
    <ErrorState
      v-else-if="isError && !data"
      title="课次详情加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <!-- 已有资料后后台刷新失败：保留下方详情，只在上方补原因与重试入口 -->
      <ErrorState
        v-if="isError"
        title="课次详情刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <section class="detail-block" aria-label="课次信息">
        <div class="sheet detail detail--session">
          <header class="session-identity">
            <p class="session-identity__name">{{ data.courseName }}</p>
            <p class="session-identity__meta">
              <span class="num">{{ sessionTimeParts(data.startsAt, data.endsAt).date }} {{ sessionTimeParts(data.startsAt, data.endsAt).time }}</span>
              <SessionStatusBadge :status="data.status" />
            </p>
            <p class="session-identity__id">课次编号 <span class="num">{{ data.id }}</span></p>
          </header>
          <dl class="kv">
            <dt>类型</dt>
            <dd>{{ data.kind === 'private' ? '私教课' : data.kind }}</dd>
            <dt>时长</dt>
            <dd><span class="num">{{ data.durationMinutes }}</span> 分钟</dd>
            <dt>教练</dt>
            <dd>{{ data.coach.name }}</dd>
            <dt>场地</dt>
            <dd>{{ data.room.name }}</dd>
            <dt>位置</dt>
            <dd :class="data.room.location ? '' : 'empty-cell'">{{ data.room.location || '—' }}</dd>
            <dt>开始时间</dt>
            <dd class="num">{{ formatDateTime(data.startsAt) || '—' }}</dd>
            <dt>结束时间</dt>
            <dd class="num">{{ formatDateTime(data.endsAt) || '—' }}</dd>
            <dt>容量</dt>
            <dd class="num">{{ data.capacity }}</dd>
            <dt>已约</dt>
            <dd class="num">{{ data.occupiedCount }}</dd>
            <dt>余位</dt>
            <dd>
              <span class="num">{{ data.availableCount }}</span>
              <span v-if="data.availableCount === 0" class="badge badge-muted">已满</span>
            </dd>
          </dl>
        </div>
        <p class="footnote">时间按浏览器时区显示。</p>
      </section>
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../../app/context'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import { ApiError, loadFailureMessage } from '../../../../shared/api/errors'
import { isEntityId, type EntityId } from '../../../../shared/api/types'
import { formatDateTime } from '../../../../shared/format'
import { invalidCourseSessionResponse, isCourseSessionView, useCourseSessionApi } from '../api'
import { sessionTimeParts } from '../sessionFormat'
import SessionStatusBadge from '../components/SessionStatusBadge.vue'

const api = useCourseSessionApi()
const route = useRoute()
// 页面挂载时路由守卫已经恢复了身份；切换账号会卸载本页并清空缓存，所以账号只在 setup 读一次。
const appContext = useAppContext()
const owner = appContext.auth.actor?.accountId ?? 'anonymous'

/** 返回链接按进入路径区分：会员从课程安排进入，前台与管理员从课程推荐进入。 */
const backLink = computed(() => {
  const role = appContext.auth.actor?.role
  return role === 'receptionist' || role === 'admin'
    ? { to: '/front/recommendations', label: '返回课程推荐' }
    : { to: '/sessions', label: '返回课程安排' }
})

/** 要查询的课次编号：从路由参数取，不是规范编号时不发请求。 */
const sessionId = computed<EntityId | undefined>(() => {
  const param = route.params.sessionId
  return typeof param === 'string' && isEntityId(param) ? param : undefined
})

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号与编号，取消信号交给接口适配。
// 2xx 响应体先过形状校验：不过就按读取失败处理，不渲染残缺内容。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: ['courseSession', owner, sessionId],
  queryFn: ({ queryKey, signal }) => {
    const requested = queryKey[2] as EntityId
    return api.getSession(requested, signal).then((view) => {
      if (!isCourseSessionView(view)) throw invalidCourseSessionResponse()
      return view
    })
  },
  // 编号不合法时根本不发请求，页面直接显示「没有找到这个课次」。
  enabled: computed(() => sessionId.value !== undefined),
})

/** 后端对「不存在」和「越权查看」统一返回 404（不泄露课次是否存在），编号不合法也归到同一种展示。 */
const notFound = computed(() => sessionId.value === undefined
  || (isError.value && error.value instanceof ApiError && error.value.status === 404))

// 编号非法的提示按角色指向来路：会员从课程安排进入，前台与管理员从课程推荐进入（与 backLink 同一判定）。
const notFoundMessage = computed(() => {
  if (sessionId.value !== undefined) return '这个课次不存在，或当前账号无法查看。'
  const fromRecommendations = backLink.value.to === '/front/recommendations'
  return fromRecommendations
    ? '课次编号应是不以 0 开头的正整数，请从课程推荐重新进入。'
    : '课次编号应是不以 0 开头的正整数，请从课程安排重新进入。'
})
</script>
