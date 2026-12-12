import type { RouteComponent } from 'vue-router'
import type { Role } from './api/types'

/** 已实现页面的懒加载入口；路由声明里没有 page 的功能渲染占位页。 */
export type PageLoader = () => Promise<RouteComponent>

export interface FeatureRoute {
  path: string
  title: string
  /** 员工视角的页面标题（如「健身卡」）：顶栏在账号角色不是会员时优先取它；没有声明时仍取 title。 */
  staffTitle?: string
  description: string
  roles: Role[]
  navigation?: boolean
  page?: PageLoader
}

export interface NavigationGroup {
  title: string
  paths: string[]
}

/** 侧栏分组按角色排列，顺序即菜单顺序。 */
export const navigationGroups: Record<Role, NavigationGroup[]> = {
  receptionist: [
    { title: '会员', paths: ['/front/members'] },
    { title: '销售与收款', paths: ['/front/sales', '/front/orders', '/front/payments'] },
    { title: '入场与预约', paths: ['/front/entries', '/front/bookings', '/front/waitlist', '/front/recommendations'] },
    { title: '公共', paths: ['/equipment'] },
  ],
  admin: [
    { title: '前台业务', paths: ['/front/members', '/front/sales', '/front/orders', '/front/payments', '/front/entries', '/front/bookings', '/front/waitlist', '/front/recommendations'] },
    { title: '管理配置', paths: ['/admin/accounts', '/admin/members', '/admin/coaches', '/admin/products', '/admin/gift-rules', '/admin/courses', '/admin/venues', '/admin/sessions'] },
    { title: '到课与器械', paths: ['/admin/attendance', '/admin/equipment'] },
    { title: '统计与查询', paths: ['/admin/reports', '/admin/logs', '/admin/reviews'] },
    { title: '公共', paths: ['/equipment'] },
  ],
  member: [
    { title: '我的', paths: ['/profile', '/orders', '/entitlements/cards', '/entitlements/packages'] },
    { title: '课程与预约', paths: ['/sessions', '/bookings', '/waitlist', '/recommendations'] },
    { title: '记录与消息', paths: ['/reviews', '/measurements', '/notifications'] },
    { title: '公共', paths: ['/equipment'] },
  ],
  coach: [
    { title: '我的教学', paths: ['/coach/sessions', '/coach/attendance', '/coach/reviews', '/coach/waitlist', '/coach/measurements'] },
    { title: '公共', paths: ['/equipment'] },
  ],
}

export const allRoles: Role[] = ['member', 'coach', 'receptionist', 'admin']
export const frontRoles: Role[] = ['receptionist', 'admin']
export const roleLabels: Record<Role, string> = {
  member: '会员', coach: '教练', receptionist: '前台', admin: '管理员',
}
/** 账号管理上线前，管理员首页先落到会员管理。 */
export const roleHome: Record<Role, string> = {
  member: '/sessions', coach: '/coach/sessions', receptionist: '/front/members', admin: '/admin/members',
}

export interface SidebarEntry {
  path: string
  title: string
  implemented: boolean
}

export interface SidebarGroup {
  title: string
  entries: SidebarEntry[]
}

/** 把角色的分组配置解析成菜单项；只保留该角色可进入且参与导航的路由。 */
export function navigationFor(role: Role, routes: FeatureRoute[]): SidebarGroup[] {
  const byPath = new Map(routes.map(route => [route.path, route]))
  return navigationGroups[role].map(group => ({
    title: group.title,
    entries: group.paths.flatMap(path => {
      const route = byPath.get(path)
      if (!route || route.navigation === false || !route.roles.includes(role)) return []
      return [{ path: route.path, title: route.title, implemented: route.page !== undefined }]
    }),
  }))
}

/** 当前路径落在入口本身或其子页面（例如会员详情属于会员资料）时高亮该入口。 */
export function isEntryCurrent(currentPath: string, entryPath: string): boolean {
  return currentPath === entryPath || currentPath.startsWith(`${entryPath}/`)
}
