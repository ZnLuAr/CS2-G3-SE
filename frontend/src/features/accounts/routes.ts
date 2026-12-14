import type { FeatureRoute } from '../../shared/navigation'

export const accountRoutes: FeatureRoute[] = [
  {
    path: '/admin/accounts', title: '账号管理', description: '管理账号和会员、教练档案关联。', roles: ['admin'],
    page: () => import('./pages/AccountListPage.vue'),
  },
]
