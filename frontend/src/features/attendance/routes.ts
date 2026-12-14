import type { FeatureRoute } from '../../shared/navigation'

export const attendanceRoutes: FeatureRoute[] = [
  {
    path: '/coach/attendance', title: '到课记录', description: '办理签到、补签、消课与缺席登记。', roles: ['coach'],
    page: () => import('./pages/AttendanceCoachListPage.vue'),
  },
  {
    path: '/admin/attendance', title: '到课管理', description: '查询到课结算并办理更正。', roles: ['admin'],
    page: () => import('./pages/AttendanceAdminListPage.vue'),
  },
  {
    path: '/coach/sessions/:sessionId/attendees', title: '学员名单', description: '查看本课学员及到课情况。', roles: ['coach'], navigation: false,
    page: () => import('./pages/CoachRosterPage.vue'),
  },
  {
    path: '/admin/attendance/sessions/:sessionId', title: '学员名单', description: '查看课次学员及到课情况。', roles: ['admin'], navigation: false,
    page: () => import('./pages/AdminRosterPage.vue'),
  },
]
