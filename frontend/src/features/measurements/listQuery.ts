import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId, type EntityId } from '../../shared/api/types'

export const PAGE_SIZES: readonly number[] = [20, 50, 100]

/** 列表页的分页状态，与地址栏查询参数一一对应；体测历史第一版不做时间范围筛选。 */
export interface MeasurementListQuery {
  page: number
  pageSize: number
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的分页；无效值回落到默认值，不报错。 */
export function parseListQuery(query: LocationQuery): MeasurementListQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
  }
}

/** 把分页写回地址栏；默认值不带参数。 */
export function toLocationQuery(query: MeasurementListQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  return result
}

/** 路由参数里的会员编号：合法时返回它，否则 undefined（页面据此不发请求）。 */
export function memberIdParam(value: unknown): EntityId | undefined {
  return isEntityId(value) ? value : undefined
}

/**
 * 把表单里的数值输入规范化成两位小数字符串，按字符串处理避免浮点失真：
 * 小数超出两位时第三位四舍五入进位（只看第三位之后的截断与否，五入需要进位时向整数部分进位）。
 * 不是非负数字格式时返回 null，交给调用方报「需是数字」。
 * 整数段的前导零去掉。
 */
export function normalizeDecimal(raw: string): string | null {
  const trimmed = raw.trim()
  if (!/^\d+(\.\d+)?$/.test(trimmed)) return null
  const [rawInt, fracPart = ''] = trimmed.split('.')
  // 整数段的前导零去掉：后端只接受「0」或不以 0 开头的整数段，不去掉的话范围检查能过、请求却被拒。
  const intPart = String(Number(rawInt))
  if (fracPart.length <= 2) return `${intPart}.${fracPart.padEnd(2, '0')}`
  // 四舍五入看第三位：>=5 进位。按字符串逐位进位，避免 Number 化的精度问题。
  const keep = fracPart.slice(0, 2)
  const rest = fracPart.slice(2)
  const roundUp = rest[0]! >= '5'
  if (!roundUp) return `${intPart}.${keep}`
  // 进位从 keep 的末位往前；carry 传到整数部分时整数加一。
  let digits = keep.split('')
  let carry = true
  for (let i = digits.length - 1; i >= 0 && carry; i -= 1) {
    if (digits[i] === '9') {
      digits[i] = '0'
    } else {
      digits[i] = String(Number(digits[i]) + 1)
      carry = false
    }
  }
  if (carry) {
    // 小数部分全部进位到整数：整数部分加一（长度最多 5 位，Number 安全）。
    return `${String(Number(intPart) + 1)}.00`
  }
  return `${intPart}.${digits.join('')}`
}

/** 表单数值的范围检查：两位小数字符串落在 [min, max] 内。 */
export function decimalInRange(value: string, min: number, max: number): boolean {
  const numeric = Number(value)
  return Number.isFinite(numeric) && numeric >= min && numeric <= max
}
