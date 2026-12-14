import type { CourseInput } from './api'

export const NAME_MAX_LENGTH = 100
export const DESCRIPTION_MAX_LENGTH = 1000
export const DURATION_MIN = 1
export const DURATION_MAX = 150
/** 默认时长的输入形状：1～150 之间不带前导 0 的整数。 */
export const DURATION_PATTERN = /^[1-9][0-9]{0,2}$/

/** 表单里的原始输入：三个可编辑字段都是字符串，类型固定私教、不进表单值。 */
export interface CourseFormValues {
  name: string
  description: string
  durationMinutes: string
}

export interface CourseFormErrors {
  name?: string
  description?: string
  durationMinutes?: string
}

/** 后端按码点计长度（Python `len`），与 JS 的 UTF-16 码元数在增补平面字符上不同，这里按码点数对齐。 */
function length(text: string): number {
  return Array.from(text).length
}

/**
 * 创建与修改共用的前端校验（服务层 `_normalize_course_input` 的镜像）：
 * 名称去首尾空白后 1～100 字；说明留空或去空白后 1～1000 字，纯空白按 null 保存；
 * 默认时长是 1～150 的整数分钟。通过时返回规范化后的输入，不通过时 errors 里有对应字段的提示。
 */
export function normalizeCourseInput(raw: CourseFormValues): { input: CourseInput | null; errors: CourseFormErrors } {
  const name = raw.name.trim()
  const description = raw.description.trim()
  const duration = raw.durationMinutes.trim()
  const errors: CourseFormErrors = {}
  if (!name) errors.name = '请填写课程名称。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `课程名称不能超过 ${NAME_MAX_LENGTH} 个字符。`
  if (description && length(description) > DESCRIPTION_MAX_LENGTH) errors.description = `课程说明不能超过 ${DESCRIPTION_MAX_LENGTH} 个字符。`
  if (!duration) errors.durationMinutes = '请填写默认时长。'
  else if (!DURATION_PATTERN.test(duration) || Number(duration) < DURATION_MIN || Number(duration) > DURATION_MAX) {
    errors.durationMinutes = `默认时长须为 ${DURATION_MIN} 至 ${DURATION_MAX} 的整数分钟。`
  }
  if (errors.name !== undefined || errors.description !== undefined || errors.durationMinutes !== undefined) {
    return { input: null, errors }
  }
  return {
    input: { name, description: description || null, kind: 'private', durationMinutes: Number(duration) },
    errors,
  }
}

/** 默认时长的展示文案。 */
export function durationLabel(minutes: number): string {
  return `${minutes} 分钟`
}
