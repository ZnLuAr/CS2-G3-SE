import type { FeatureRoute } from '../../shared/navigation'

export const reportRoutes: FeatureRoute[] = [
  { path: '/admin/reports', title: '经营统计', description: '查询经营、权益、课程及教练统计。', roles: ['admin'], page: () => import('./pages/ReportsPage.vue') },
]
