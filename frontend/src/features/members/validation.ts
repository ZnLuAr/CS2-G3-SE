import type { MemberInput } from './api'

export const NAME_MAX_LENGTH = 100
export const PHONE_MAX_LENGTH = 32

export interface MemberFormErrors {
  name?: string
  phone?: string
}

/** 后端按码点计长度（Python `len`），与 JS 的 UTF-16 码元数在增补平面字符上不同，这里按码点数对齐。 */
function length(text: string): number {
  return Array.from(text).length
}

/**
 * 提交时的规范化口径：去首尾空白，空字符串转为 null；不做长度校验。
 * 修改资料页用同一个口径比较原值、提交值与核实取回的最新值，三者是否相同只看内容。
 */
export function canonicalMemberInput(raw: { name: string; phone: string | null }): MemberInput {
  const phone = (raw.phone ?? '').trim()
  return { name: raw.name.trim(), phone: phone || null }
}

/** 两份输入规范化后是否相同。 */
export function sameMemberInput(left: MemberInput, right: MemberInput): boolean {
  return left.name === right.name && left.phone === right.phone
}

/**
 * 建档与修改资料共用的前端校验（合同 12.3.1 `create_member` 的输入规则）：
 * 去首尾空白后姓名 1～100 字，联系方式留空或 1～32 字。通过时返回规范化后的输入，不通过时 errors 里有对应字段的提示。
 */
export function normalizeMemberInput(raw: { name: string; phone: string }): { input: MemberInput | null; errors: MemberFormErrors } {
  const { name, phone } = canonicalMemberInput(raw)
  const errors: MemberFormErrors = {}
  if (!name) errors.name = '请填写姓名。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `姓名不能超过 ${NAME_MAX_LENGTH} 个字符。`
  if (phone && length(phone) > PHONE_MAX_LENGTH) errors.phone = `联系方式不能超过 ${PHONE_MAX_LENGTH} 个字符。`
  if (errors.name !== undefined || errors.phone !== undefined) return { input: null, errors }
  return { input: { name, phone: phone || null }, errors }
}

/**
 * 存储里读回的冻结输入是否还是合法的建档输入；被手改过的记录不能拿去重试。
 * 存进去的是规范化后的值，所以读回来再过一遍规范化必须得到一模一样的输入：纯空白的姓名、带首尾空格的字段都过不了。
 */
export function isMemberInput(value: unknown): value is MemberInput {
  if (!value || typeof value !== 'object') return false
  const { name, phone } = value as Record<string, unknown>
  if (typeof name !== 'string' || (phone !== null && typeof phone !== 'string')) return false
  const normalized = normalizeMemberInput({ name, phone: phone ?? '' })
  return normalized.input !== null && normalized.input.name === name && normalized.input.phone === phone
}
