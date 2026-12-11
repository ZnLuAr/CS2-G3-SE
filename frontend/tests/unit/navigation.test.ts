import { describe, expect, it } from 'vitest'
import { featureRoutes } from '../../src/features/routes'
import { isEntryCurrent, navigationFor, navigationGroups, roleHome } from '../../src/shared/navigation'
import type { Role } from '../../src/shared/api/types'

describe('侧栏导航分组', () => {
  it.each([
    ['receptionist', [1, 3, 4, 1]],
    ['admin', [8, 8, 2, 3, 1]],
    ['member', [4, 4, 3, 1]],
    ['coach', [4, 1]],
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
      .toEqual(['/admin/accounts', '/admin/coaches', '/admin/equipment', '/admin/members', '/admin/products', '/equipment', '/front/bookings', '/front/members', '/front/orders', '/front/waitlist'])
    // 会员的「我的资料」与会员详情共用详情页，随详情页一起算已实现；课程安排随后挂上页面；通知页与我的订单挂上页面后也已实现；我的候补随候补页挂上。
    const member = navigationFor('member', featureRoutes).flatMap(group => group.entries)
    expect(member.filter(entry => entry.implemented).map(entry => entry.path).sort()).toEqual(['/bookings', '/equipment', '/notifications', '/orders', '/profile', '/sessions', '/waitlist'])
    // 前台的已实现入口按侧栏渲染顺序排列（会员分组在前，销售与预约分组在中，器械在公共分组）；订单查询随订单页挂上，候补办理随候补页挂上。
    const front = navigationFor('receptionist', featureRoutes).flatMap(group => group.entries)
    expect(front.filter(entry => entry.implemented).map(entry => entry.path)).toEqual(['/front/members', '/front/orders', '/front/bookings', '/front/waitlist', '/equipment'])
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
