import type { FeatureRoute } from '../../shared/navigation'

export const measurementRoutes: FeatureRoute[] = [
  {
    path: '/measurements',
    title: '我的体测',
    description: '查询本人体测历史与对比结果。',
    roles: ['member'],
    page: () => import('./pages/MemberMeasurementsPage.vue'),
  },
  // 教练课表（FE-10）上线前的过渡入口：从侧栏「我的教学」点入，输入会员编号进入业务页；
  // FE-10 接入学员名单入口时由那个单元替换或删除本条并同步 frontend.md §3。
  {
    path: '/coach/measurements',
    title: '会员体测',
    description: '输入会员编号进入体测页。',
    roles: ['coach'],
    page: () => import('./pages/CoachMemberMeasurementsPage.vue'),
  },
  {
    path: '/coach/members/:memberId/measurements',
    title: '会员体测',
    description: '按授权录入体测并查询可见历史。',
    roles: ['coach'],
    navigation: false,
    page: () => import('./pages/CoachMemberMeasurementsPage.vue'),
  },
]
