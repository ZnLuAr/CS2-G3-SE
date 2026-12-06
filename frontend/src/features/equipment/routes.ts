import { allRoles, type FeatureRoute } from '../../shared/navigation'

export const equipmentRoutes: FeatureRoute[] = [
  { path: '/equipment', title: '器械与报修', description: '查询器械资料并提交故障报修。', roles: allRoles, page: () => import('./pages/EquipmentListPage.vue') },
  { path: '/equipment/:equipmentId', title: '器械详情', description: '查看器械资料、状态与维修记录。', roles: allRoles, navigation: false, page: () => import('./pages/EquipmentDetailPage.vue') },
  { path: '/equipment/:equipmentId/fault-report', title: '器械报修', description: '提交选定器械的故障情况。', roles: allRoles, navigation: false, page: () => import('./pages/EquipmentFaultReportPage.vue') },
  { path: '/admin/equipment', title: '器械管理', description: '维护器械资料、维修明细与状态处理。', roles: ['admin'], page: () => import('./pages/EquipmentListPage.vue') },
  { path: '/admin/equipment/new', title: '器械建档', description: '录入器械的资产编号、名称与位置。', roles: ['admin'], navigation: false, page: () => import('./pages/EquipmentCreatePage.vue') },
  { path: '/admin/equipment/:equipmentId/edit', title: '修改器械资料', description: '修改器械的名称与位置。', roles: ['admin'], navigation: false, page: () => import('./pages/EquipmentEditPage.vue') },
]
