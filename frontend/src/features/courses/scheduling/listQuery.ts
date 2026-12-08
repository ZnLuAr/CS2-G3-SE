import type { LocationQuery, LocationQueryRaw } from 'vue-router'
import { isEntityId } from '../../../shared/api/types'
import type { SessionStatus } from '../sessions/api'
import { addOneDay, isCalendarDate, PAGE_SIZES, type SessionStatusView } from '../sessions/listQuery'
import type { ScheduleListParams } from './api'

/** 排课管理页的路由路径；排课与取消课次的待核实记录的「去处理」也跳到这里。 */
export const ADMIN_SESSIONS_PATH = '/admin/sessions'

/** 排课管理页的筛选与分页状态，与地址栏查询参数一一对应。 */
export interface ScheduleQuery {
  page: number
  pageSize: number
  start: string
  end: string
  status: SessionStatusView
  coachId: string
  roomId: string
}

/** 管理页默认看全部状态：管理课次要能看到已完成与已取消的记录，地址栏不带参数。类型写成字面量，比较后能排除掉它。 */
export const DEFAULT_SCHEDULE_STATUS: 'all' = 'all'

const STATUS_VALUES: readonly SessionStatusView[] = ['all', 'scheduled', 'completed', 'cancelled']

/** 状态分段按钮的选项与文案。 */
export const SCHEDULE_STATUS_OPTIONS: ReadonlyArray<{ value: SessionStatusView; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'scheduled', label: '已排课' },
  { value: 'completed', label: '已完成' },
  { value: 'cancelled', label: '已取消' },
]

/** 日期窗口草稿的校验结果：缺一边、次序颠倒、都是最大日期；合法或都没填时为 null。 */
export type DateWindowError = 'missing' | 'order' | 'maxDay'

/**
 * 校验筛选条里正在填写的起止日期：只填了一边报 missing，开始晚于结束报 order。
 * 两个都是最大日期 9999-12-31 时窗口发不出去（结束日期无法再加一天，接口只接受 start < end），按 maxDay 处理。
 * 还不是合法日历日期的输入（浏览器日期框清空过程中的中间值）不报错。
 */
export function dateWindowError(start: string, end: string): DateWindowError | null {
  if (start === '' && end === '') return null
  if (start === '' || end === '') return 'missing'
  if (!isCalendarDate(start) || !isCalendarDate(end)) return null
  if (start > end) return 'order'
  if (start === '9999-12-31' && end === '9999-12-31') return 'maxDay'
  return null
}

function text(query: LocationQuery, key: string): string {
  const value = query[key]
  return typeof value === 'string' ? value : ''
}

/** 读取地址栏里的分页、日期窗口、状态、教练与场地；无效值回落到默认值，不报错。日期成对、次序正确才一起生效。 */
export function parseScheduleQuery(query: LocationQuery): ScheduleQuery {
  const page = Number(text(query, 'page'))
  const size = Number(text(query, 'pageSize'))
  const start = text(query, 'start')
  const end = text(query, 'end')
  const status = text(query, 'status')
  const coachId = text(query, 'coachId')
  const roomId = text(query, 'roomId')
  const datesValid = start !== '' && end !== '' && isCalendarDate(start) && isCalendarDate(end) && start <= end
    && !(start === '9999-12-31' && end === '9999-12-31')
  return {
    page: Number.isInteger(page) && page >= 1 ? page : 1,
    pageSize: PAGE_SIZES.includes(size) ? size : 20,
    start: datesValid ? start : '',
    end: datesValid ? end : '',
    status: STATUS_VALUES.includes(status as SessionStatusView) ? (status as SessionStatusView) : DEFAULT_SCHEDULE_STATUS,
    coachId: isEntityId(coachId) ? coachId : '',
    roomId: isEntityId(roomId) ? roomId : '',
  }
}

/** 把筛选与分页写回地址栏；默认值不带参数（状态「全部」是默认，不写）。 */
export function toScheduleLocationQuery(query: ScheduleQuery): LocationQueryRaw {
  const result: LocationQueryRaw = {}
  if (query.page !== 1) result.page = String(query.page)
  if (query.pageSize !== 20) result.pageSize = String(query.pageSize)
  if (query.start && query.end) {
    result.start = query.start
    result.end = query.end
  }
  if (query.status !== DEFAULT_SCHEDULE_STATUS) result.status = query.status
  if (query.coachId) result.coachId = query.coachId
  if (query.roomId) result.roomId = query.roomId
  return result
}

/** 是否有筛选条件生效：状态、日期窗口、教练、场地任一。 */
export function hasScheduleFilters(query: ScheduleQuery): boolean {
  return query.status !== DEFAULT_SCHEDULE_STATUS || Boolean(query.start && query.end) || Boolean(query.coachId) || Boolean(query.roomId)
}

/**
 * 转为列表接口参数：日期窗口前含后不含（结束日期加一天），状态「全部」不带。
 * 结束日期是最大日期 9999-12-31 时加一天会溢出，改为原样发送；起止都是最大日期的单日窗口在解析处已被拒绝。
 */
export function toScheduleListParams(query: ScheduleQuery): ScheduleListParams {
  const params: ScheduleListParams = { page: query.page, pageSize: query.pageSize }
  if (query.start && query.end) {
    params.start = query.start
    params.end = query.end === '9999-12-31' ? query.end : addOneDay(query.end)
  }
  if (query.status !== DEFAULT_SCHEDULE_STATUS) params.status = query.status
  if (query.coachId) params.coachId = query.coachId
  if (query.roomId) params.roomId = query.roomId
  return params
}
