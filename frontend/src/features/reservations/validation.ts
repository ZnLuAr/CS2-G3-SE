import { isEntityId, type EntityId } from '../../shared/api/types'
import type { BookingInput } from './api'

/** 课包编号输入的说明文字：权益查询接入前课包按编号输入（过渡方案）。 */
export const LESSON_PACKAGE_HINT = '输入会员本人的私教课包编号（可在购课记录或前台查询）。'

export interface BookingFormErrors {
  memberId?: string
  sessionId?: string
  lessonPackageId?: string
}

const ID_MESSAGES: Record<keyof BookingInput, string> = {
  memberId: '会员编号应是不以 0 开头的正整数。',
  sessionId: '课次编号应是不以 0 开头的正整数。',
  lessonPackageId: '课包编号应是不以 0 开头的正整数。',
}

const REQUIRED_MESSAGES: Record<keyof BookingInput, string> = {
  memberId: '请填写会员编号。',
  sessionId: '请填写课次编号。',
  lessonPackageId: '请填写课包编号。',
}

/**
 * 代预约输入的前端校验：三个编号都必填且是不以 0 开头的正整数。
 * 通过时返回输入原值（编号本就不带空白以外的内容），不通过时 errors 里有对应字段的提示。
 */
export function normalizeBookingInput(raw: { memberId: string; sessionId: string; lessonPackageId: string }): { input: BookingInput | null; errors: BookingFormErrors } {
  const errors: BookingFormErrors = {}
  const fields: Array<keyof BookingInput> = ['memberId', 'sessionId', 'lessonPackageId']
  for (const field of fields) {
    const value = raw[field].trim()
    if (value === '') errors[field] = REQUIRED_MESSAGES[field]
    else if (!isEntityId(value)) errors[field] = ID_MESSAGES[field]
  }
  if (errors.memberId !== undefined || errors.sessionId !== undefined || errors.lessonPackageId !== undefined) {
    return { input: null, errors }
  }
  return { input: { memberId: raw.memberId.trim(), sessionId: raw.sessionId.trim(), lessonPackageId: raw.lessonPackageId.trim() }, errors }
}

/**
 * 存储里读回的冻结输入是否还是合法的预约输入；被手改过的记录不能拿去核实。
 * 三个编号都必须是完整的业务编号字符串。
 */
export function isBookingInput(value: unknown): value is BookingInput {
  if (!value || typeof value !== 'object') return false
  const { memberId, sessionId, lessonPackageId } = value as Record<string, unknown>
  return isEntityId(memberId) && isEntityId(sessionId) && isEntityId(lessonPackageId)
}

/** 取消预约的待核实输入：只有预约编号。 */
export interface BookingCancelInput {
  bookingId: EntityId
}

export function isBookingCancelInput(value: unknown): value is BookingCancelInput {
  if (!value || typeof value !== 'object') return false
  return isEntityId((value as Record<string, unknown>).bookingId)
}
