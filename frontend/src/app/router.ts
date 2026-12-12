import { createRouter, createWebHistory, type RouterHistory } from 'vue-router'
import type { Role } from '../shared/api/types'
import { roleHome } from '../shared/navigation'
import { featureRoutes } from '../features/routes'
import type { AuthStore } from '../features/auth/store'
import LoginPage from '../features/auth/LoginPage.vue'
import FeaturePage from '../shared/components/FeaturePage.vue'
import StatusPage from './StatusPage.vue'

declare module 'vue-router' {
  interface RouteMeta {
    public?: boolean
    roles: Role[]
    title?: string
    staffTitle?: string
    description?: string
  }
}

export function createAppRouter(
  auth: AuthStore,
  // 默认 history base 跟随构建 base（import.meta.env.BASE_URL），子路径
  // 部署时页面地址与静态资源使用同一前缀；调用方显式传入时不受影响。
  history: RouterHistory = createWebHistory(import.meta.env.BASE_URL),
  hasFatalError: () => boolean = () => false,
) {
  const router = createRouter({
    history,
    routes: [
      { path: '/', name: 'home', component: FeaturePage, meta: { roles: [] } },
      { path: '/login', name: 'login', component: LoginPage, meta: { public: true, roles: [] } },
      ...featureRoutes.map(({ path, title, staffTitle, description, roles, page }) => ({
        path, component: page ?? FeaturePage, meta: { title, staffTitle, description, roles },
      })),
      // 状态页也带标题：已登录时顶栏显示它，作为本页唯一的 h1。
      { path: '/forbidden', name: 'forbidden', component: StatusPage, props: { kind: 'forbidden' }, meta: { title: '无权访问', roles: [] } },
      { path: '/service-unavailable', name: 'unavailable', component: StatusPage, props: { kind: 'unavailable' }, meta: { title: '服务暂时不可用', public: true, roles: [] } },
      { path: '/:pathMatch(.*)*', name: 'not-found', component: StatusPage, props: { kind: 'not-found' }, meta: { title: '页面不存在', public: true, roles: [] } },
    ],
  })
  router.beforeEach(async (to) => {
    await auth.restoreSession()
    if (auth.restoreError && to.name !== 'unavailable') return { name: 'unavailable' }
    if (hasFatalError() && to.name !== 'unavailable') return { name: 'unavailable' }
    if (to.meta.public) {
      if (to.name === 'login' && auth.actor) return roleHome[auth.actor.role]
      return true
    }
    if (!auth.actor) return { name: 'login' }
    if (to.name === 'home') return roleHome[auth.actor.role]
    if (to.meta.roles.length && !to.meta.roles.includes(auth.actor.role)) return { name: 'forbidden' }
    return true
  })
  return router
}
