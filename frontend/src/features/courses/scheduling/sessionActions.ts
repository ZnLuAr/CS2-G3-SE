import type { EntityId, Role } from '../../../shared/api/types'
import type { CourseSessionView } from '../sessions/api'
import { sessionTimeParts } from '../sessions/sessionFormat'
import { ADMIN_SESSIONS_PATH } from './listQuery'

/**
 * 取消、结束课次在排课管理页与课次详情页之间共用的判断与文案。
 * 两页各画自己的入口，判定与措辞只在这里定义一次。
 */

/** 回到课次列表的页面：会员是课程安排，教练是我的课表，管理员是排课管理。 */
export function sessionsPathFor(role: Role | undefined): string {
  if (role === 'coach') return '/coach/sessions'
  if (role === 'admin') return ADMIN_SESSIONS_PATH
  return '/sessions'
}

/**
 * 课次名单页的地址：教练看本课的学员名单，管理员在到课管理里看这节课次的名单并办理结算。
 * 名单页与到课管理由到课功能提供，这里只放链接。动作区只对教练与管理员显示，教练以外的角色都按管理员的名单页算。
 */
export function rosterPathFor(role: Role | undefined, sessionId: EntityId): string {
  return role === 'coach' ? `/coach/sessions/${sessionId}/attendees` : `/admin/attendance/sessions/${sessionId}`
}

/**
 * 现在能不能结束课次：课次还在已排课状态，并且已经下课。
 * 最终以后端的判断为准，这里只提前拦住明显不可用的情况。
 */
export function canCompleteSession(session: Pick<CourseSessionView, 'status' | 'endsAt'>, now = Date.now()): boolean {
  const endsAt = Date.parse(session.endsAt)
  return session.status === 'scheduled' && Number.isFinite(endsAt) && endsAt < now
}

/** 确认对话框里说明操作对象的一句：课次编号、课程名、上课时间（按浏览器时区）。 */
export function sessionTarget(session: CourseSessionView): string {
  const parts = sessionTimeParts(session.startsAt, session.endsAt)
  return `课次编号 ${session.id}，${session.courseName}，${parts.date} ${parts.time}。`
}

/** 结束课次的请求还没有确认结果时，站内离开确认的说明：排课管理页与课次详情页共用这一条。 */
export const COMPLETE_LEAVE = '结束课次的请求还没有确认结果。离开后页面不再跟进核实；课次是否已结束，以列表里的状态为准。'
