import type { RouteLocationNormalizedLoaded } from 'vue-router'
import type { OperationSpecs } from '../shared/pendingCommands'
import { CREATE_MEMBER_PATH } from '../features/members/listQuery'
import { isMemberInput } from '../features/members/validation'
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
 * 当前路由是否是某个操作自己的处理页：处理页有待核实面板，外壳不再重复显示横幅。
 * 按路由记录比较，不比较地址栏字符串：记录的 path 是注册时的模式（不带尾斜杠），地址写成 /front/members/new/ 时同样能对上。
 */
export function isPendingHandler(route: Pick<RouteLocationNormalizedLoaded, 'matched'>): boolean {
  const leaf = route.matched[route.matched.length - 1]
  return leaf !== undefined && Object.values(pendingSpecs).some(spec => spec.path === leaf.path)
}
