import type { CoachInput } from './api'

export const NAME_MAX_LENGTH = 100
export const PHONE_MAX_LENGTH = 32

export interface CoachFormErrors {
  name?: string
  phone?: string
}

/** 后端按码点计长度（Python `len`），与 JS 的 UTF-16 码元数在增补平面字符上不同，这里按码点数对齐。 */
function length(text: string): number {
  return Array.from(text).length
}

/**
 * 建档与修改资料共用的前端校验（合同 13.2.1 的教练输入规则）：
 * 去首尾空白后姓名 1～100 字，联系方式留空或 1～32 字。通过时返回规范化后的输入，不通过时 errors 里有对应字段的提示。
 */
export function normalizeCoachInput(raw: { name: string; phone: string }): { input: CoachInput | null; errors: CoachFormErrors } {
  const name = raw.name.trim()
  const phone = raw.phone.trim()
  const errors: CoachFormErrors = {}
  if (!name) errors.name = '请填写姓名。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `姓名不能超过 ${NAME_MAX_LENGTH} 个字符。`
  if (phone && length(phone) > PHONE_MAX_LENGTH) errors.phone = `联系方式不能超过 ${PHONE_MAX_LENGTH} 个字符。`
  if (errors.name !== undefined || errors.phone !== undefined) return { input: null, errors }
  return { input: { name, phone: phone || null }, errors }
}
