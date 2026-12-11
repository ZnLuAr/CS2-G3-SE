import type {
  DurationGymCardInput, LessonPackageInput, StartPolicy, VisitGymCardInput,
} from './api'

/** 与后端合同一致的输入上限：名称按码点计长，计数不超过 2^31−1。 */
export const NAME_MAX_LENGTH = 100
export const COUNT_MAX = 2147483647
/** 输入框里的价格：不带前导零的 1～8 位整数，可带一位或两位小数，发送前补足两位（与后端同一规则）。 */
const PRICE_PATTERN = /^(?:0|[1-9]\d{0,7})(?:\.\d{1,2})?$/
const COUNT_PATTERN = /^\d+$/

/** 表单各字段的行内错误；提交后由 422 的 fields 回填同一批键。 */
export interface ProductFormErrors {
  name?: string
  price?: string
  validDays?: string
  totalEntries?: string
  lessonCredits?: string
}

/** 输入框草稿：计数与可空天数都是文本框，空串表示未填写。 */
export interface DurationGymCardDraft {
  name: string
  price: string
  validDays: string
  startPolicy: StartPolicy
}

export interface VisitGymCardDraft {
  name: string
  price: string
  totalEntries: string
}

export interface LessonPackageDraft {
  name: string
  price: string
  lessonCredits: string
  validDays: string
}

/** 后端按码点计长度（Python len），与 JS 的 UTF-16 码元数在增补平面字符上不同，这里按码点数对齐。 */
function length(text: string): number {
  return Array.from(text).length
}

function checkName(raw: string, errors: ProductFormErrors): string {
  const name = raw.trim()
  if (!name) errors.name = '产品名称不能为空，且不超过 100 个字符。'
  else if (length(name) > NAME_MAX_LENGTH) errors.name = `产品名称不能为空，且不超过 ${NAME_MAX_LENGTH} 个字符。`
  return name
}

/** 校验并规范化价格：通过时返回补足两位小数的字符串，例如 399 → 399.00。 */
function checkPrice(raw: string, errors: ProductFormErrors): string {
  const price = raw.trim()
  if (!PRICE_PATTERN.test(price)) {
    errors.price = '产品价格格式不合法，最多两位小数，且不低于 0.01。'
    return price
  }
  const value = Number(price)
  if (!(value >= 0.01)) {
    errors.price = '产品价格格式不合法，最多两位小数，且不低于 0.01。'
    return price
  }
  return value.toFixed(2)
}

/** 校验计数输入（有效天数、入场次数、课节数共用）：正整数且不超过上限，通过时返回数字。 */
function checkCount(raw: string, message: string, errors: ProductFormErrors, field: keyof ProductFormErrors): number | null {
  const text = raw.trim()
  if (!COUNT_PATTERN.test(text)) {
    errors[field] = message
    return null
  }
  const value = Number(text)
  if (!Number.isInteger(value) || value < 1 || value > COUNT_MAX) {
    errors[field] = message
    return null
  }
  return value
}

/** 期限卡草稿 → 条款输入；任一字段不通过时 input 为 null，errors 里有对应提示。 */
export function normalizeDurationInput(draft: DurationGymCardDraft): { input: DurationGymCardInput | null; errors: ProductFormErrors } {
  const errors: ProductFormErrors = {}
  const name = checkName(draft.name, errors)
  const price = checkPrice(draft.price, errors)
  const validDays = checkCount(draft.validDays, '有效天数必须是 1 以上的整数。', errors, 'validDays')
  const input = errors.name === undefined && errors.price === undefined && errors.validDays === undefined
    ? { kind: 'duration' as const, name, price, validDays: validDays as number, startPolicy: draft.startPolicy }
    : null
  return { input, errors }
}

/** 次卡草稿 → 条款输入。 */
export function normalizeVisitInput(draft: VisitGymCardDraft): { input: VisitGymCardInput | null; errors: ProductFormErrors } {
  const errors: ProductFormErrors = {}
  const name = checkName(draft.name, errors)
  const price = checkPrice(draft.price, errors)
  const totalEntries = checkCount(draft.totalEntries, '入场次数必须是 1 以上的整数。', errors, 'totalEntries')
  const input = errors.name === undefined && errors.price === undefined && errors.totalEntries === undefined
    ? { kind: 'visit' as const, name, price, totalEntries: totalEntries as number }
    : null
  return { input, errors }
}

/** 私教课包草稿 → 条款输入：有效天数留空表示长期有效（null）。 */
export function normalizeLessonPackageInput(draft: LessonPackageDraft): { input: LessonPackageInput | null; errors: ProductFormErrors } {
  const errors: ProductFormErrors = {}
  const name = checkName(draft.name, errors)
  const price = checkPrice(draft.price, errors)
  const lessonCredits = checkCount(draft.lessonCredits, '课节数必须是 1 以上的整数。', errors, 'lessonCredits')
  let validDays: number | null = null
  if (draft.validDays.trim() !== '') {
    validDays = checkCount(draft.validDays, '有效天数必须是 1 以上的整数，或留空表示长期有效。', errors, 'validDays')
  }
  const ok = errors.name === undefined && errors.price === undefined
    && errors.lessonCredits === undefined && errors.validDays === undefined
  const input = ok
    ? { name, price, lessonCredits: lessonCredits as number, validDays }
    : null
  return { input, errors }
}

/**
 * 两份条款是否完全一致：建档结果未知时按名称搜到记录后，用它区分「查到同值记录」与「同名但条款不同」。
 * 比较用规范化后的输入值（价格两位小数、天数与次数是数字），不是输入框原文。
 */
export function sameDurationTerms(input: DurationGymCardInput, view: { name: string; price: string; validDays: number; startPolicy: StartPolicy }): boolean {
  return view.name === input.name && view.price === input.price
    && view.validDays === input.validDays && view.startPolicy === input.startPolicy
}

export function sameVisitTerms(input: VisitGymCardInput, view: { name: string; price: string; totalEntries: number }): boolean {
  return view.name === input.name && view.price === input.price && view.totalEntries === input.totalEntries
}

export function sameLessonPackageTerms(input: LessonPackageInput, view: { name: string; price: string; lessonCredits: number; validDays: number | null }): boolean {
  return view.name === input.name && view.price === input.price
    && view.lessonCredits === input.lessonCredits && view.validDays === input.validDays
}
