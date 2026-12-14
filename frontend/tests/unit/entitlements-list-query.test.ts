import { describe, expect, it } from 'vitest'
import {
  PAGE_SIZES, gymCardDetailPath, hasEntitlementFilters, isCalendarDate, packageDetailPath,
  parseEntitlementListQuery, toEntitlementLocationQuery, toGymCardListParams, toPackageListParams,
} from '../../src/features/products/entitlements/listQuery'

describe('权益列表查询参数', () => {
  it('从地址栏读取筛选与分页，无效值回落默认', () => {
    expect(parseEntitlementListQuery({}, 'cards', 'member')).toEqual({
      page: 1, pageSize: 20, memberId: '', kind: 'all', status: 'all', originKind: 'all', validOn: '', expiresBefore: '',
    })
    expect(parseEntitlementListQuery({ page: '0', pageSize: '30', kind: 'x', status: 'x', originKind: 'x' }, 'cards', 'member'))
      .toMatchObject({ page: 1, pageSize: 20, kind: 'all', status: 'all', originKind: 'all' })
    expect(parseEntitlementListQuery(
      { page: '3', pageSize: '100', kind: 'visit', status: 'void', originKind: 'gift', validOn: '2026-12-01', expiresBefore: '2027-01-01' },
      'cards', 'staff',
    )).toEqual({
      page: 3, pageSize: 100, memberId: '', kind: 'visit', status: 'void', originKind: 'gift', validOn: '2026-12-01', expiresBefore: '2027-01-01',
    })
    // 无效日期回落为空，不部分生效。
    expect(parseEntitlementListQuery({ validOn: '2026-02-30', expiresBefore: '2026-1-1' }, 'cards', 'member'))
      .toMatchObject({ validOn: '', expiresBefore: '' })
  })

  it('会员视角忽略地址栏里的会员编号；员工视角只接受合法编号', () => {
    expect(parseEntitlementListQuery({ memberId: '12' }, 'cards', 'member')).toMatchObject({ memberId: '' })
    expect(parseEntitlementListQuery({ memberId: '12' }, 'packages', 'staff')).toMatchObject({ memberId: '12' })
    expect(parseEntitlementListQuery({ memberId: 'abc' }, 'cards', 'staff')).toMatchObject({ memberId: '' })
    expect(parseEntitlementListQuery({ memberId: '012' }, 'cards', 'staff')).toMatchObject({ memberId: '' })
  })

  it('课包视图不读种类与来源条件', () => {
    expect(parseEntitlementListQuery({ kind: 'visit', originKind: 'gift' }, 'packages', 'member'))
      .toMatchObject({ kind: 'all', originKind: 'all' })
  })

  it('默认值不写回地址栏，非默认逐项带出', () => {
    const defaults = parseEntitlementListQuery({}, 'cards', 'member')
    expect(toEntitlementLocationQuery(defaults, 'cards')).toEqual({})
    expect(toGymCardListParams(defaults)).toEqual({ page: 1, pageSize: 20 })
    expect(toPackageListParams(parseEntitlementListQuery({}, 'packages', 'member'))).toEqual({ page: 1, pageSize: 20 })

    const scoped = parseEntitlementListQuery(
      { memberId: '12', kind: 'visit', status: 'void', originKind: 'gift', validOn: '2026-12-01', expiresBefore: '2027-01-01', page: '2', pageSize: '50' },
      'cards', 'staff',
    )
    expect(toEntitlementLocationQuery(scoped, 'cards')).toEqual({
      memberId: '12', kind: 'visit', status: 'void', originKind: 'gift', validOn: '2026-12-01', expiresBefore: '2027-01-01', page: '2', pageSize: '50',
    })
    expect(toGymCardListParams(scoped)).toEqual({
      page: 2, pageSize: 50, memberId: '12', kind: 'visit', status: 'void', originKind: 'gift', validOn: '2026-12-01', expiresBefore: '2027-01-01',
    })
    // 课包视图不写种类与来源，接口参数同样不带。
    const scopedPackage = parseEntitlementListQuery({ memberId: '12', status: 'void', validOn: '2026-12-01' }, 'packages', 'staff')
    expect(toEntitlementLocationQuery(scopedPackage, 'packages')).toEqual({ memberId: '12', status: 'void', validOn: '2026-12-01' })
    expect(toPackageListParams(scopedPackage)).toEqual({ page: 1, pageSize: 20, memberId: '12', status: 'void', validOn: '2026-12-01' })
  })

  it('hasEntitlementFilters：会员定位不算筛选条件', () => {
    expect(hasEntitlementFilters(parseEntitlementListQuery({}, 'cards', 'staff'), 'cards')).toBe(false)
    expect(hasEntitlementFilters(parseEntitlementListQuery({ memberId: '12' }, 'cards', 'staff'), 'cards')).toBe(false)
    expect(hasEntitlementFilters(parseEntitlementListQuery({ kind: 'visit' }, 'cards', 'member'), 'cards')).toBe(true)
    expect(hasEntitlementFilters(parseEntitlementListQuery({ originKind: 'gift' }, 'cards', 'member'), 'cards')).toBe(true)
    expect(hasEntitlementFilters(parseEntitlementListQuery({ status: 'void' }, 'cards', 'member'), 'cards')).toBe(true)
    expect(hasEntitlementFilters(parseEntitlementListQuery({ validOn: '2026-12-01' }, 'cards', 'member'), 'cards')).toBe(true)
    expect(hasEntitlementFilters(parseEntitlementListQuery({ validOn: '2026-12-01' }, 'packages', 'member'), 'packages')).toBe(true)
  })

  it('isCalendarDate 拒绝非真实日期', () => {
    expect(isCalendarDate('2026-02-28')).toBe(true)
    expect(isCalendarDate('2028-02-29')).toBe(true)
    expect(isCalendarDate('2026-02-30')).toBe(false)
    expect(isCalendarDate('2027-02-29')).toBe(false)
    expect(isCalendarDate('2026-1-1')).toBe(false)
    expect(isCalendarDate('')).toBe(false)
  })

  it('详情路径由编号拼接；每页条数档位固定', () => {
    expect(gymCardDetailPath('31')).toBe('/entitlements/cards/31')
    expect(packageDetailPath('41')).toBe('/entitlements/packages/41')
    expect(PAGE_SIZES).toEqual([20, 50, 100])
  })
})
