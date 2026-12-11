import type { AccountRole } from './api'

/** 角色的中文显示名；账号列表、详情与创建表单共用。 */
export const ACCOUNT_ROLES: ReadonlyArray<{ value: AccountRole; label: string }> = [
  { value: 'member', label: '会员' },
  { value: 'coach', label: '教练' },
  { value: 'receptionist', label: '前台' },
  { value: 'admin', label: '管理员' },
]

export function roleLabel(role: AccountRole): string {
  return ACCOUNT_ROLES.find(item => item.value === role)?.label ?? role
}

export interface AccountFormErrors {
  username?: string
  password?: string
  /** 后端 422 的 role 字段错误也显示在下拉框下。 */
  role?: string
}

/**
 * 创建账号的前端校验（合同 9.3）：用户名去首尾空白并转小写后是 3～50 位字母、数字、下划线；
 * 密码用原值（不去空白）6～32 位字母、数字、下划线、短横线。HTTP 层 validator 与后端 Service 是同一套规则。
 */
export function normalizeAccountInput(raw: { username: string; password: string; role: AccountRole }): {
  input: { username: string; password: string; role: AccountRole } | null
  errors: AccountFormErrors
} {
  const username = raw.username.trim().toLowerCase()
  const errors: AccountFormErrors = {}
  if (!username) errors.username = '请填写用户名。'
  else if (!/^[a-z0-9_]{3,50}$/.test(username)) errors.username = '用户名需为 3～50 位字母、数字或下划线。'
  if (!raw.password) errors.password = '请填写密码。'
  else if (!/^[A-Za-z0-9_-]{6,32}$/.test(raw.password)) errors.password = '密码需为 6～32 位字母、数字、下划线或短横线。'
  if (errors.username !== undefined || errors.password !== undefined) return { input: null, errors }
  return { input: { username, password: raw.password, role: raw.role }, errors }
}
