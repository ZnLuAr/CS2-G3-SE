import { describe, expect, it } from 'vitest'
import { featureRoutes } from '../../src/features/routes'
import { isEntryCurrent, navigationFor, navigationGroups, roleHome } from '../../src/shared/navigation'
import type { Role } from '../../src/shared/api/types'

describe('侧栏导航分组', () => {
  it.each([
    ['receptionist', [1, 3, 4, 1]],
    ['admin', [8, 8, 2, 3, 1]],
    ['member', [4, 4, 3, 1]],
    // 教练的「会员体测」是教练课表功能上线前的过渡入口。
    ['coach', [5, 1]],
  ] as const)('%s 的分组与条目数为 %j，每条都能解析成该角色可进入的路由', (role, counts) => {
    const groups = navigationFor(role, featureRoutes)
    expect(groups.map(group => group.entries.length)).toEqual(counts)
    const configured = navigationGroups[role].reduce((sum, group) => sum + group.paths.length, 0)
    expect(groups.flatMap(group => group.entries)).toHaveLength(configured)
    for (const group of groups) {
      for (const entry of group.entries) {
        const route = featureRoutes.find(item => item.path === entry.path)
        expect(route?.roles, `${role} 应能进入 ${entry.path}`).toContain(role)
      }
    }
  })

  it('只有声明了页面的入口算已实现，其余在侧栏只变暗', () => {
    const admin = navigationFor('admin', featureRoutes).flatMap(group => group.entries)
    expect(admin.filter(entry => entry.implemented).map(entry => entry.path).sort())
      .toEqual(['/admin/accounts', '/admin/attendance', '/admin/coaches', '/admin/courses', '/admin/equipment', '/admin/gift-rules', '/admin/logs', '/admin/members', '/admin/products', '/admin/reports', '/admin/reviews', '/admin/sessions', '/admin/venues', '/equipment', '/front/bookings', '/front/entries', '/front/members', '/front/orders', '/front/recommendations', '/front/sales', '/front/waitlist'])
    // 会员的「我的资料」与会员详情共用详情页，随详情页一起算已实现；「我的体测」随体测功能上线；课程安排、通知页、我的订单、我的预约、我的候补与入场登记挂上页面后也已实现；权益列表（健身卡与课包）随权益页面挂上；运行日志随日志页实现；课程推荐与「我的评价」评价页随各自页面挂上；经营统计页随报表单元交付；排课管理页随排课单元上线。
    const member = navigationFor('member', featureRoutes).flatMap(group => group.entries)
    expect(member.filter(entry => entry.implemented).map(entry => entry.path).sort()).toEqual(['/bookings', '/entitlements/cards', '/entitlements/packages', '/equipment', '/measurements', '/notifications', '/orders', '/profile', '/recommendations', '/reviews', '/sessions', '/waitlist'])
    // 教练侧的体测过渡入口、课表、到课记录、课次候补人数、课次评价与器械浏览入口已实现；业务页本身 navigation: false 不进侧栏。
    const coach = navigationFor('coach', featureRoutes).flatMap(group => group.entries)
    expect(coach.filter(entry => entry.implemented).map(entry => entry.path).sort()).toEqual(['/coach/attendance', '/coach/measurements', '/coach/reviews', '/coach/sessions', '/coach/waitlist', '/equipment'])
    // 前台的已实现入口按侧栏渲染顺序排列（会员分组在前，销售与预约分组在中，器械在公共分组）；订单查询随订单页挂上，候补办理随候补页挂上；课程推荐随推荐页挂上。
    const front = navigationFor('receptionist', featureRoutes).flatMap(group => group.entries)
    expect(front.filter(entry => entry.implemented).map(entry => entry.path)).toEqual(['/front/members', '/front/sales', '/front/orders', '/front/entries', '/front/bookings', '/front/waitlist', '/front/recommendations', '/equipment'])
  })
  it('子页面也高亮所属入口，相似前缀不算', () => {
    expect(isEntryCurrent('/front/members', '/front/members')).toBe(true)
    expect(isEntryCurrent('/front/members/12/edit', '/front/members')).toBe(true)
    expect(isEntryCurrent('/front/members-archive', '/front/members')).toBe(false)
  })

  it('管理员首页在账号管理上线前指向会员管理', () => {
    expect(roleHome.admin).toBe('/admin/members')
    expect((Object.keys(roleHome) as Role[]).every(role => featureRoutes.some(route => route.path === roleHome[role] && route.roles.includes(role)))).toBe(true)
  })
})
