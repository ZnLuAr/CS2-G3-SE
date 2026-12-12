import type { RouteLocationNormalizedLoaded } from 'vue-router'
import type { OperationSpecs, PendingCommand } from '../shared/pendingCommands'
import { CREATE_MEMBER_PATH } from '../features/members/listQuery'
import { isMemberInput } from '../features/members/validation'
import { ADMIN_SESSIONS_PATH } from '../features/courses/scheduling/listQuery'
import { isSessionCancelInput, isSessionCreateInput } from '../features/courses/scheduling/api'
import { formatShortDateTime } from '../shared/format'
import { ENTRY_REGISTER_PATH } from '../features/sales/entries/routes'
import { isEntryInput } from '../features/sales/entries/validation'
import { FAULT_REPORT_PATH, faultReportPath, truncateCodePoints } from '../features/equipment/listQuery'
import { isFaultReportInput } from '../features/equipment/validation'
import { isEntityId } from '../shared/api/types'
import { isGymCardSaleInput, isLessonPackageSaleInput } from '../features/sales/validation'
import { BOOKINGS_PATH } from '../features/reservations/listQuery'
import { isBookingCancelInput, isBookingInput } from '../features/reservations/validation'
import { WAITLIST_PATH } from '../features/reservations/waitlist/listQuery'

/**
 * 可核实操作在前端的登记：读回记录时校验输入形状，横幅据此说明是哪笔业务并给出处理页。
 * 给 shared/pendingCommands.ts 的 OPERATIONS 加操作名时，这里要同时补一项，否则过不了类型检查。
 */
export const pendingSpecs: OperationSpecs = {
  create_member: {
    validate: isMemberInput,
    label: '建档结果待核实',
    describe: input => (isMemberInput(input) ? input.name : ''),
    path: CREATE_MEMBER_PATH,
  },
  register_entry: {
    validate: isEntryInput,
    label: '入场登记结果待核实',
    describe: input => (isEntryInput(input) ? `会员 ${input.memberId}` : ''),
    path: ENTRY_REGISTER_PATH,
  },
  create_session: {
    validate: isSessionCreateInput,
    label: '排课结果待核实',
    describe: input => (isSessionCreateInput(input) ? `${formatShortDateTime(input.startsAt)} 开始的课次` : ''),
    path: ADMIN_SESSIONS_PATH,
  },
  cancel_session: {
    validate: isSessionCancelInput,
    label: '取消课次结果待核实',
    describe: input => (isSessionCancelInput(input) ? `课次 ${input.sessionId}` : ''),
    path: ADMIN_SESSIONS_PATH,
  },
  report_fault: {
    validate: isFaultReportInput,
    label: '报修结果待核实',
    describe: input => {
      if (!isFaultReportInput(input)) return ''
      const description = truncateCodePoints(input.description, 20)
      const overflow = Array.from(input.description).length > 20 ? '…' : ''
      return `器械 ${input.equipmentId}的报修（${description}${overflow}）`
    },
    path: FAULT_REPORT_PATH,
    href: input => (isFaultReportInput(input) ? faultReportPath(input.equipmentId) : '/equipment'),
  },
  sell_gym_card: {
    validate: isGymCardSaleInput,
    label: '售卡结果待核实',
    describe: input => (isGymCardSaleInput(input) ? `会员 ${input.memberId} 的健身房卡` : ''),
    path: '/front/sales',
  },
  sell_lesson_package: {
    validate: isLessonPackageSaleInput,
    label: '售课包结果待核实',
    describe: input => (isLessonPackageSaleInput(input) ? `会员 ${input.memberId} 的私教课包` : ''),
    path: '/front/sales',
  },
  book: {
    validate: isBookingInput,
    label: '预约结果待核实',
    describe: input => (isBookingInput(input) ? `课次 ${input.sessionId}` : ''),
    path: BOOKINGS_PATH,
  },
  cancel_booking: {
    validate: isBookingCancelInput,
    label: '取消预约结果待核实',
    describe: input => (isBookingCancelInput(input) ? `预约 ${input.bookingId}` : ''),
    path: BOOKINGS_PATH,
  },
  join_waitlist: {
    // 加入候补的输入与代预约同形（会员、课次、课包三个编号），复用同一份形状校验。
    validate: isBookingInput,
    label: '候补结果待核实',
    describe: input => (isBookingInput(input) ? `课次 ${input.sessionId}` : ''),
    path: WAITLIST_PATH,
  },
}

/**
 * 当前页面自己会接管的记录不显示横幅：处理页有待核实面板，外壳不再重复提示自己那条记录，
 * 别的记录（其他器械的报修、别的业务的建档）照常显示。逐条过滤而不是整条隐藏横幅：
 * 器械 7 的报修页只接管器械 7 的记录，不该把器械 6 的处理入口也藏掉。
 * 建档页接管本账号的 create_member 记录；报修页接管挂在路由参数那件器械上的 report_fault 记录；
 * 我的预约页接管本账号的预约与取消预约记录，我的候补页接管加入候补记录；销售办理页接管本账号的销售待核实记录；
 * 入场登记页接管本账号的 register_entry 记录；排课管理页接管 create_session 与 cancel_session 记录（页面有待核实面板）。
 * 按路由记录比较，不比较地址栏字符串：记录的 path 是注册时的模式（不带尾斜杠），地址写成 /front/members/new/ 时同样能对上。
 */
export function isHandledOnRoute(route: Pick<RouteLocationNormalizedLoaded, 'matched' | 'params'>, record: PendingCommand): boolean {
  const leaf = route.matched[route.matched.length - 1]
  if (leaf === undefined) return false
  if (leaf.path === CREATE_MEMBER_PATH) return record.operation === 'create_member'
  if (leaf.path === ENTRY_REGISTER_PATH) return record.operation === 'register_entry'
  if (leaf.path === ADMIN_SESSIONS_PATH) return record.operation === 'create_session' || record.operation === 'cancel_session'
  if (leaf.path === FAULT_REPORT_PATH) {
    if (record.operation !== 'report_fault' || !isFaultReportInput(record.input)) return false
    const param = route.params.equipmentId
    return typeof param === 'string' && isEntityId(param) && record.input.equipmentId === param
  }
  if (leaf.path === BOOKINGS_PATH) return record.operation === 'book' || record.operation === 'cancel_booking'
  if (leaf.path === WAITLIST_PATH) return record.operation === 'join_waitlist'
  if (leaf.path === '/front/sales') return record.operation === 'sell_gym_card' || record.operation === 'sell_lesson_package'
  return false
}
