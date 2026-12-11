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
      .toEqual(['/admin/accounts', '/admin/coaches', '/admin/equipment', '/admin/members', '/admin/products', '/equipment', '/front/entries', '/front/members', '/front/orders', '/front/sales'])
    // 前台分组的已实现入口：会员管理、入场登记与销售订单、销售办理，公共器械页也已挂上页面。
    const receptionist = navigationFor('receptionist', featureRoutes).flatMap(group => group.entries)
    expect(receptionist.filter(entry => entry.implemented).map(entry => entry.path).sort())
      .toEqual(['/equipment', '/front/entries', '/front/members', '/front/orders', '/front/sales'])
    // 会员的「我的资料」与会员详情共用详情页，随详情页一起算已实现；健身卡与课包列表、我的订单、通知页与课程安排都已挂上页面。
    const member = navigationFor('member', featureRoutes).flatMap(group => group.entries)
    expect(member.filter(entry => entry.implemented).map(entry => entry.path).sort()).toEqual(['/entitlements/cards', '/entitlements/packages', '/equipment', '/notifications', '/orders', '/profile', '/sessions'])
    expect(member.find(entry => entry.path === '/bookings')).toMatchObject({ implemented: false })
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
