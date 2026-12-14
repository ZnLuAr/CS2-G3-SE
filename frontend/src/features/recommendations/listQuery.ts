import type { LocationQueryRaw } from 'vue-router'
import { isEntityId, type EntityId } from '../../shared/api/types'

/** 「显示数量」分段控件的快捷档；地址栏里的其他 1～20 值仍被接受（收藏链接不失效）。 */
export const TOP_N_OPTIONS: readonly number[] = [3, 5, 10, 20]

export const DEFAULT_TOP_N = 3

/**
 * 解析地址栏里的显示数量。地址栏的查询值是字符串（如 `?topN=7`），先转成整数；
 * 快捷档内的值直接用，不在选项内但落在 1～20 的整数也接受（合同允许 1～20，选项只是快捷档），
 * 其余（含缺失、非数字、越界）回落默认 3。
 */
export function parseTopN(value: unknown): number {
  const parsed = typeof value === 'string' && value !== '' ? Number(value) : value
  if (typeof parsed !== 'number' || !Number.isSafeInteger(parsed)) return DEFAULT_TOP_N
  if (TOP_N_OPTIONS.includes(parsed)) return parsed
  return parsed >= 1 && parsed <= 20 ? parsed : DEFAULT_TOP_N
}

/** 解析地址栏里的目标会员编号：不是规范编号时回落空串（前台页按「未选会员」处理）。 */
export function parseMemberId(value: unknown): string {
  return typeof value === 'string' && isEntityId(value) ? value : ''
}

/** 写回地址栏：默认显示数量与空编号不带参数。 */
export function toLocationQuery(query: { memberId: string; topN: number }): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.memberId) result.memberId = query.memberId
  if (query.topN !== DEFAULT_TOP_N) result.topN = String(query.topN)
  return result
}

/** 按 Unicode 码点截断字符串（不按 UTF-16 单元）：姓名关键字超长时在发请求前截断。 */
export function truncateCodePoints(value: string, limit: number): string {
  return Array.from(value).slice(0, limit).join('')
}
