import { isEntityId, type EntityId } from '../../shared/api/types'
import type { EquipmentInput, EquipmentUpdateInput } from './api'

export const ASSET_CODE_MAX_LENGTH = 50
export const NAME_MAX_LENGTH = 100
export const LOCATION_MAX_LENGTH = 100
export const DESCRIPTION_MAX_LENGTH = 1000

export interface EquipmentFormErrors {
  assetCode?: string
  name?: string
  location?: string
  description?: string
}

/** 后端按码点计长度（Python `len`），与 JS 的 UTF-16 码元数在增补平面字符上不同，这里按码点数对齐。 */
function length(text: string): number {
  return Array.from(text).length
}

/**
 * 建档的前端校验（与 Service 的 `_require_text` 同一规则）：去首尾空白后资产编号 1～50 字、
 * 名称与位置各 1～100 字。通过时返回三个值都已 trim 的输入，不通过时 errors 里有对应字段的提示。
 */
export function normalizeEquipmentInput(raw: { assetCode: string; name: string; location: string }): { input: EquipmentInput | null; errors: EquipmentFormErrors } {
  const assetCode = raw.assetCode.trim()
  const name = raw.name.trim()
  const location = raw.location.trim()
  const errors: EquipmentFormErrors = {}
  if (!assetCode) errors.assetCode = '请填写资产编号。'
  else if (length(assetCode) > ASSET_CODE_MAX_LENGTH) errors.assetCode = `资产编号不能超过 ${ASSET_CODE_MAX_LENGTH} 个字符。`
  if (!name) errors.name = '请填写名称。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `名称不能超过 ${NAME_MAX_LENGTH} 个字符。`
  if (!location) errors.location = '请填写位置。'
  else if (length(location) > LOCATION_MAX_LENGTH) errors.location = `位置不能超过 ${LOCATION_MAX_LENGTH} 个字符。`
  if (errors.assetCode !== undefined || errors.name !== undefined || errors.location !== undefined) return { input: null, errors }
  return { input: { assetCode, name, location }, errors }
}

/** 修改资料的前端校验；规则与建档页的名称、位置一致。 */
export function normalizeEquipmentUpdateInput(raw: { name: string; location: string }): { input: EquipmentUpdateInput | null; errors: EquipmentFormErrors } {
  const name = raw.name.trim()
  const location = raw.location.trim()
  const errors: EquipmentFormErrors = {}
  if (!name) errors.name = '请填写名称。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `名称不能超过 ${NAME_MAX_LENGTH} 个字符。`
  if (!location) errors.location = '请填写位置。'
  else if (length(location) > LOCATION_MAX_LENGTH) errors.location = `位置不能超过 ${LOCATION_MAX_LENGTH} 个字符。`
  if (errors.name !== undefined || errors.location !== undefined) return { input: null, errors }
  return { input: { name, location }, errors }
}

/** 报修的前端校验：去首尾空白后 1～1000 字。 */
export function normalizeDescription(raw: string): { description: string | null; errors: EquipmentFormErrors } {
  const description = raw.trim()
  if (!description) return { description: null, errors: { description: '请填写故障描述。' } }
  if (length(description) > DESCRIPTION_MAX_LENGTH) return { description: null, errors: { description: `故障描述不能超过 ${DESCRIPTION_MAX_LENGTH} 个字符。` } }
  return { description, errors: {} }
}

/** 待核实记录里冻结的报修输入：器械编号与提交时已规范化的故障描述。 */
export interface FaultReportInput {
  equipmentId: EntityId
  description: string
}

/** 判断读回的报修输入是不是合法形状：描述必须原样通过 normalizeDescription（已去首尾空白、1～1000 个码点）。 */
export function isFaultReportInput(value: unknown): value is FaultReportInput {
  if (!value || typeof value !== 'object') return false
  const { equipmentId, description } = value as Record<string, unknown>
  return isEntityId(equipmentId)
    && typeof description === 'string'
    && description === normalizeDescription(description).description
}
