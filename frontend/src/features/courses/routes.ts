import type { FeatureRoute } from '../../shared/navigation'

export const courseRoutes: FeatureRoute[] = [
  {
    path: '/sessions', title: '课程安排', description: '浏览即将开课的课次与预约入口。', roles: ['member'],
    page: () => import('./sessions/pages/MemberSchedulePage.vue'),
  },
  {
    // 员工从课程推荐页下钻课次：HTTP 侧本就允许全部角色（合同 17.4），前端路由只放开到推荐页的进入方；
    // 教练进课次详情来自排课单元（动作区只对本课教练显示）
    path: '/sessions/:sessionId', title: '课次详情', description: '查看课次时间、教练与可用余位。', roles: ['member', 'receptionist', 'admin', 'coach'], navigation: false,
    page: () => import('./sessions/pages/SessionDetailPage.vue'),
  },
  {
    path: '/coach/sessions', title: '我的课表', description: '查看本人授课安排与学员名单。', roles: ['coach'],
    page: () => import('./sessions/pages/CoachSchedulePage.vue'),
  },
  { path: '/admin/coaches', title: '教练管理', description: '维护教练资料与状态。', roles: ['admin'], page: () => import('./coaches/pages/CoachListPage.vue') },
  { path: '/admin/courses', title: '课程管理', description: '维护课程模板与课程标签。', roles: ['admin'], page: () => import('./templates/pages/CourseListPage.vue') },
  { path: '/admin/venues', title: '场地管理', description: '维护上课场地与可用状态。', roles: ['admin'], page: () => import('./venues/pages/RoomListPage.vue') },
  {
    path: '/admin/sessions', title: '排课管理', description: '创建与管理课次安排。', roles: ['admin'],
    page: () => import('./scheduling/pages/AdminSchedulePage.vue'),
  },
]
