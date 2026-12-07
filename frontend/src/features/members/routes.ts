import { frontRoles, type FeatureRoute } from '../../shared/navigation'

export const memberRoutes: FeatureRoute[] = [
  // 会员的「我的资料」与前台的会员详情共用一个页面：页面按路由参数还是账号关联的 memberId 决定查谁。
  {
    path: '/profile', title: '我的资料', description: '查询本人会员资料及关联权益、预约和订单。', roles: ['member'],
    page: () => import('./pages/MemberDetailPage.vue'),
  },
  {
    path: '/front/members', title: '会员资料', description: '建立会员档案、查询与维护资料。', roles: frontRoles,
    page: () => import('./pages/MemberListPage.vue'),
  },
  {
    path: '/front/members/new', title: '会员建档', description: '为会员建立档案。', roles: frontRoles, navigation: false,
    page: () => import('./pages/MemberCreatePage.vue'),
  },
  {
    path: '/front/members/:memberId', title: '会员详情', description: '查看会员档案与关联业务。', roles: frontRoles, navigation: false,
    page: () => import('./pages/MemberDetailPage.vue'),
  },
  // 修改资料只从详情页进入：载入原值回填，保存后回详情。
  {
    path: '/front/members/:memberId/edit', title: '修改资料', description: '修改会员姓名与联系方式。', roles: frontRoles, navigation: false,
    page: () => import('./pages/MemberEditPage.vue'),
  },
  {
    path: '/admin/members', title: '会员管理', description: '管理会员档案与归档状态。', roles: ['admin'],
    page: () => import('./pages/MemberListPage.vue'),
  },
]
