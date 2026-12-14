import { describe, expect, it, vi } from 'vitest'
import type { ApiClient } from '../../src/shared/api/client'
import { createAccountApi, isAccountView, type AccountView } from '../../src/features/accounts/api'
import { hasListFilters, parseListQuery, toListParams, toLocationQuery } from '../../src/features/accounts/listQuery'
import { normalizeAccountInput, roleLabel } from '../../src/features/accounts/validation'

const VIEW: AccountView = { id: '9007199254740993', username: 'alice', role: 'member', isActive: true, memberId: '12', coachId: null }

describe('账号 API 适配', () => {
  it('isAccountView 判断 2xx 响应体是不是合同形状的账号对象', () => {
    expect(isAccountView(VIEW)).toBe(true)
    expect(isAccountView({ ...VIEW, memberId: null, coachId: '13', isActive: false, role: 'admin' })).toBe(true)
    const bad = [
      null, '', {}, { ...VIEW, id: '012' }, { ...VIEW, id: 1062 }, { ...VIEW, username: '' },
      { ...VIEW, role: 'boss' }, { ...VIEW, isActive: 'yes' }, { ...VIEW, memberId: 12 }, { ...VIEW, coachId: '01' },
    ]
    for (const value of bad) expect(isAccountView(value), JSON.stringify(value)).toBe(false)
  })

  it('列表请求把筛选与分页作为查询参数发送到 /accounts，并带上取消信号', async () => {
    const request = vi.fn().mockResolvedValue({ items: [], total: 0, page: 2, pageSize: 50 })
    const api = createAccountApi({ request } as unknown as ApiClient)
    const controller = new AbortController()
    await api.listAccounts({ page: 2, pageSize: 50, keyword: 'ali', isActive: true }, controller.signal)
    expect(request).toHaveBeenCalledWith({
      method: 'GET', url: '/accounts', params: { page: 2, pageSize: 50, keyword: 'ali', isActive: true }, signal: controller.signal,
    })
    await api.listAccounts({ page: 1, pageSize: 20 })
    expect(request.mock.calls[1]![0].signal).toBeUndefined()
  })

  it('详情请求使用十进制字符串编号', async () => {
    const request = vi.fn().mockResolvedValue(VIEW)
    const api = createAccountApi({ request } as unknown as ApiClient)
    await api.getAccount('9007199254740993')
    expect(request).toHaveBeenCalledWith({ method: 'GET', url: '/accounts/9007199254740993' })
  })

  it('创建 POST 把用户名、密码与角色发到 /accounts', async () => {
    const request = vi.fn().mockResolvedValue(VIEW)
    const api = createAccountApi({ request } as unknown as ApiClient)
    await api.createAccount({ username: 'new_user', password: 'pw1234', role: 'receptionist' })
    expect(request).toHaveBeenCalledWith({
      method: 'POST', url: '/accounts', data: { username: 'new_user', password: 'pw1234', role: 'receptionist' },
    })
  })

  it('停用恢复 POST isActive 布尔到 /{id}/active', async () => {
    const request = vi.fn().mockResolvedValue(VIEW)
    const api = createAccountApi({ request } as unknown as ApiClient)
    await api.setAccountActive('12', false)
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/accounts/12/active', data: { isActive: false } })
  })

  it('首次关联用 POST、移交用 PUT，请求体只带一个档案编号', async () => {
    const request = vi.fn().mockResolvedValue(VIEW)
    const api = createAccountApi({ request } as unknown as ApiClient)
    await api.linkAccountProfile('12', { memberId: '34' })
    expect(request).toHaveBeenCalledWith({ method: 'POST', url: '/accounts/12/profile-link', data: { memberId: '34' } })
    await api.linkAccountProfile('12', { coachId: '13' })
    expect(request.mock.calls[1]![0]).toEqual({ method: 'POST', url: '/accounts/12/profile-link', data: { coachId: '13' } })
    await api.relinkAccountProfile('12', { memberId: '35' })
    expect(request.mock.calls[2]![0]).toEqual({ method: 'PUT', url: '/accounts/12/profile-link', data: { memberId: '35' } })
    await api.relinkAccountProfile('12', { coachId: '14' })
    expect(request.mock.calls[3]![0]).toEqual({ method: 'PUT', url: '/accounts/12/profile-link', data: { coachId: '14' } })
  })
})

describe('账号列表查询参数与地址栏互转', () => {
  it('缺省或无效的地址栏参数回落到默认值，isActive 只认 true/false', () => {
    expect(parseListQuery({})).toEqual({ page: 1, pageSize: 20, keyword: '', isActive: undefined })
    expect(parseListQuery({ page: '0', pageSize: '30', isActive: 'maybe', keyword: ['a', 'b'] }))
      .toEqual({ page: 1, pageSize: 20, keyword: '', isActive: undefined })
    expect(parseListQuery({ keyword: '  ali  ' })).toMatchObject({ keyword: 'ali' })
    expect(parseListQuery({ isActive: 'true' }).isActive).toBe(true)
    expect(parseListQuery({ isActive: 'false' }).isActive).toBe(false)
    expect(parseListQuery({ keyword: 'a'.repeat(150) }).keyword).toBe('a'.repeat(50))
  })

  it('写回地址栏时省略默认值，转成接口参数时省略空筛选项', () => {
    const defaults = parseListQuery({})
    expect(toLocationQuery(defaults)).toEqual({})
    expect(toListParams(defaults)).toEqual({ page: 1, pageSize: 20 })
    const filtered = parseListQuery({ page: '2', pageSize: '50', keyword: 'ali', isActive: 'false' })
    expect(toLocationQuery(filtered)).toEqual({ page: '2', pageSize: '50', keyword: 'ali', isActive: 'false' })
    expect(toListParams(filtered)).toEqual({ page: 2, pageSize: 50, keyword: 'ali', isActive: false })
    expect(hasListFilters(filtered)).toBe(true)
    expect(hasListFilters(defaults)).toBe(false)
  })
})

describe('账号创建表单校验', () => {
  it('用户名去首尾空白并转小写后 3～50 位字母数字下划线', () => {
    expect(normalizeAccountInput({ username: '  New_User ', password: 'pw1234', role: 'member' }).input)
      .toEqual({ username: 'new_user', password: 'pw1234', role: 'member' })
    expect(normalizeAccountInput({ username: '', password: 'pw1234', role: 'member' }).errors).toEqual({ username: '请填写用户名。' })
    expect(normalizeAccountInput({ username: 'ab', password: 'pw1234', role: 'member' }).errors)
      .toEqual({ username: '用户名需为 3～50 位字母、数字或下划线。' })
    expect(normalizeAccountInput({ username: '用户名', password: 'pw1234', role: 'member' }).errors.username)
      .toBe('用户名需为 3～50 位字母、数字或下划线。')
    expect(normalizeAccountInput({ username: 'a'.repeat(51), password: 'pw1234', role: 'member' }).errors.username)
      .toBe('用户名需为 3～50 位字母、数字或下划线。')
  })

  it('密码用原值 6～32 位字母数字下划线短横线，不去空白', () => {
    expect(normalizeAccountInput({ username: 'alice', password: 'pw1234', role: 'member' }).input).not.toBeNull()
    expect(normalizeAccountInput({ username: 'alice', password: '', role: 'member' }).errors).toEqual({ password: '请填写密码。' })
    expect(normalizeAccountInput({ username: 'alice', password: 'pw123', role: 'member' }).errors)
      .toEqual({ password: '密码需为 6～32 位字母、数字、下划线或短横线。' })
    expect(normalizeAccountInput({ username: 'alice', password: '密码密码', role: 'member' }).errors.password)
      .toBe('密码需为 6～32 位字母、数字、下划线或短横线。')
    expect(normalizeAccountInput({ username: 'alice', password: ' pw1234 ', role: 'member' }).errors.password)
      .toBe('密码需为 6～32 位字母、数字、下划线或短横线。')
    expect(normalizeAccountInput({ username: 'alice', password: 'a'.repeat(33), role: 'member' }).errors.password)
      .toBe('密码需为 6～32 位字母、数字、下划线或短横线。')
  })

  it('角色中文名按合同四值映射', () => {
    expect(roleLabel('member')).toBe('会员')
    expect(roleLabel('coach')).toBe('教练')
    expect(roleLabel('receptionist')).toBe('前台')
    expect(roleLabel('admin')).toBe('管理员')
  })
})
