import { frontRoles, type FeatureRoute } from '../../shared/navigation'

export const memberRoutes: FeatureRoute[] = [
  { path: '/profile', title: '我的资料', description: '查询本人会员资料及关联权益、预约和订单。', roles: ['member'] },
  {
    path: '/front/members', title: '会员资料', description: '建立会员档案、查询与维护资料。', roles: frontRoles,
    page: () => import('./pages/MemberListPage.vue'),
  },
  { path: '/front/members/new', title: '会员建档', description: '为会员建立档案。', roles: frontRoles, navigation: false },
  { path: '/front/members/:memberId', title: '会员详情', description: '查看会员档案与关联业务。', roles: frontRoles, navigation: false },
  { path: '/front/members/:memberId/edit', title: '修改资料', description: '修改会员姓名与联系方式。', roles: frontRoles, navigation: false },
  {
    path: '/admin/members', title: '会员管理', description: '管理会员档案与归档状态。', roles: ['admin'],
    page: () => import('./pages/MemberListPage.vue'),
  },
]
