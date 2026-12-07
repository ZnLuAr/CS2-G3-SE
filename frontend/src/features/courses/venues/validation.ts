import type { RoomInput } from './api'

export const NAME_MAX_LENGTH = 100
export const LOCATION_MAX_LENGTH = 200

export interface RoomFormErrors {
  name?: string
  location?: string
}

/** 后端按码点计长度（Python `len`），与 JS 的 UTF-16 码元数在增补平面字符上不同，这里按码点数对齐。 */
function length(text: string): number {
  return Array.from(text).length
}

/**
 * 建档与修改资料共用的前端校验（合同 13.2.1 的场地输入规则）：
 * 去首尾空白后名称 1～100 字，位置留空或 1～200 字。通过时返回规范化后的输入，不通过时 errors 里有对应字段的提示。
 */
export function normalizeRoomInput(raw: { name: string; location: string }): { input: RoomInput | null; errors: RoomFormErrors } {
  const name = raw.name.trim()
  const location = raw.location.trim()
  const errors: RoomFormErrors = {}
  if (!name) errors.name = '请填写名称。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `名称不能超过 ${NAME_MAX_LENGTH} 个字符。`
  if (location && length(location) > LOCATION_MAX_LENGTH) errors.location = `位置不能超过 ${LOCATION_MAX_LENGTH} 个字符。`
  if (errors.name !== undefined || errors.location !== undefined) return { input: null, errors }
  return { input: { name, location: location || null }, errors }
}
