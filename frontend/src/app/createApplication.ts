import { createApp, ref } from 'vue'
import { createPinia } from 'pinia'
import { QueryClient, VueQueryPlugin } from '@tanstack/vue-query'
import type { RouterHistory } from 'vue-router'
import App from './App.vue'
import { appContextKey } from './context'
import { pendingSpecs } from './pendingOperations'
import { createAppRouter } from './router'
import { createApiClient } from '../shared/api/client'
import { createPendingCommandsStore } from '../shared/pendingCommands'
import { createAuthApi } from '../features/auth/api'
import { createAuthStore, type AuthStore } from '../features/auth/store'
import { createLogsApi, logsApiKey } from '../features/operation-logs/api'
import { createCoachApi, coachApiKey } from '../features/courses/coaches/api'
import { createMemberApi, memberApiKey } from '../features/members/api'
import { createReviewApi, reviewApiKey } from '../features/reviews/api'
import { createEquipmentApi, equipmentApiKey } from '../features/equipment/api'
import { courseSessionApiKey, createCourseSessionApi } from '../features/courses/sessions/api'
import { attendanceApiKey, createAttendanceApi } from '../features/attendance/api'
import { courseApiKey, createCourseApi } from '../features/courses/templates/api'
import { createMeasurementApi, measurementApiKey } from '../features/measurements/api'
import { createRoomApi, roomApiKey } from '../features/courses/venues/api'
import { createSchedulingApi, schedulingApiKey } from '../features/courses/scheduling/api'
import { createSalesApi, salesApiKey } from '../features/sales/api'
import { accountApiKey, createAccountApi } from '../features/accounts/api'
import { createEntitlementApi, entitlementApiKey } from '../features/products/entitlements/api'
import { createEntryApi, entryApiKey } from '../features/sales/entries/api'
import { createNotificationApi, notificationApiKey } from '../features/notifications/api'
import { createProductsApi, productsApiKey } from '../features/products/api'
import { createGiftRulesApi, giftRulesApiKey } from '../features/products/gift-rules/api'
import { createRecommendationApi, recommendationApiKey } from '../features/recommendations/api'
import { createReportsApi, reportsApiKey } from '../features/reports/api'
import { createReservationsApi, reservationApiKey } from '../features/reservations/api'
import { createWaitlistApi, waitlistApiKey } from '../features/reservations/waitlist/api'

/** 每个应用实例拥有独立身份、HTTP 请求生命周期与查询缓存。 */
export function createApplication(options: { history?: RouterHistory; storage?: Storage; baseURL?: string } = {}) {
  const pinia = createPinia()
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } })
  const fatalMessage = ref<string | null>(null)
  // 待核实记录与登录凭据放在同一个 sessionStorage 里，按账号隔离，刷新后由横幅与建档页恢复。
  const pendingCommands = createPendingCommandsStore({ storage: options.storage ?? window.sessionStorage, specs: pendingSpecs })(pinia)
  let auth: AuthStore | undefined
  let router: ReturnType<typeof createAppRouter> | undefined
  const client = createApiClient({
    // 空值回退的 API 基址随构建 base 派生：根路径构建仍是 /api，
    // 子路径构建（如 /gym/）为 /gym/api，经前置网关剥前缀后到达无前缀的后端。
    baseURL: (options.baseURL ?? import.meta.env.VITE_API_BASE_URL)?.trim() || `${import.meta.env.BASE_URL}api`,
    getAccessToken: () => auth?.accessToken ?? null,
    onError(error) {
      if (error.payload.action === 'login') {
        auth?.clearSession()
        if (router?.currentRoute.value.name !== 'login') void router?.replace({ name: 'login' })
      } else if (error.payload.action === 'exit') {
        fatalMessage.value = error.message
        void queryClient.cancelQueries()
        client.cancelRequests()
        void router?.replace({ name: 'unavailable' })
      }
    },
  })
  auth = createAuthStore({
    api: createAuthApi(client),
    storage: options.storage ?? window.sessionStorage,
    clearPrivateState() {
      client.cancelRequests()
      void queryClient.cancelQueries()
      queryClient.clear()
    },
  })(pinia)
  router = createAppRouter(auth, options.history, () => fatalMessage.value !== null)
  const app = createApp(App)
  app.use(pinia)
  app.use(VueQueryPlugin, { queryClient })
  app.use(router)
  app.provide(appContextKey, { auth, fatalMessage, pendingCommands, pendingSpecs })
  app.provide(memberApiKey, createMemberApi(client))
  app.provide(logsApiKey, createLogsApi(client))
  app.provide(reviewApiKey, createReviewApi(client))
  app.provide(coachApiKey, createCoachApi(client))
  app.provide(equipmentApiKey, createEquipmentApi(client))
  app.provide(courseSessionApiKey, createCourseSessionApi(client))
  app.provide(attendanceApiKey, createAttendanceApi(client))
  app.provide(courseApiKey, createCourseApi(client))
  app.provide(measurementApiKey, createMeasurementApi(client))
  app.provide(roomApiKey, createRoomApi(client))
  app.provide(schedulingApiKey, createSchedulingApi(client))
  app.provide(salesApiKey, createSalesApi(client))
  app.provide(accountApiKey, createAccountApi(client))
  app.provide(entitlementApiKey, createEntitlementApi(client))
  app.provide(entryApiKey, createEntryApi(client))
  app.provide(notificationApiKey, createNotificationApi(client))
  app.provide(productsApiKey, createProductsApi(client))
  app.provide(giftRulesApiKey, createGiftRulesApi(client))
  app.provide(recommendationApiKey, createRecommendationApi(client))
  app.provide(reportsApiKey, createReportsApi(client))
  app.provide(reservationApiKey, createReservationsApi(client))
  app.provide(waitlistApiKey, createWaitlistApi(client))
  return { app, auth, router, queryClient, client, fatalMessage, pendingCommands }
}
