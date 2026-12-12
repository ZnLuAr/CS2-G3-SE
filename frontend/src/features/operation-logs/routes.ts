import type { FeatureRoute } from '../../shared/navigation'

export const logRoutes: FeatureRoute[] = [
  { path: '/admin/logs', title: '运行日志', description: '按固定快照查询脱敏日志。', roles: ['admin'], page: () => import('./pages/LogsPage.vue') },
]
