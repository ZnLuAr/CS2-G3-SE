import type { SessionStatus } from './api'

/** 课次状态的中文名，与命令行的用词一致。 */
export const SESSION_STATUS_LABELS: Record<SessionStatus, string> = {
  scheduled: '已排课',
  completed: '已完成',
  cancelled: '已取消',
}

/** 状态徽标的色调类：已排课复用绿点徽标，已完成灰描边，已取消红字描边。 */
export function sessionStatusTone(status: SessionStatus): string {
  if (status === 'scheduled') return 'badge badge-ok'
  if (status === 'completed') return 'badge badge-muted'
  return 'badge badge-off'
}

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function clock(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 时间单元格的第二行：同一天只写时分，跨天写「HH:mm – MM-DD HH:mm」。 */
export function sessionTimeParts(startsAt: string, endsAt: string): { date: string; time: string } {
  const start = new Date(startsAt)
  const end = new Date(endsAt)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime())) return { date: '', time: '' }
  const date = `${start.getFullYear()}-${pad(start.getMonth() + 1)}-${pad(start.getDate())}`
  const startTime = clock(start)
  const sameDay = start.getFullYear() === end.getFullYear()
    && start.getMonth() === end.getMonth()
    && start.getDate() === end.getDate()
  const time = sameDay ? `${startTime}–${clock(end)}`
    : `${startTime} – ${pad(end.getMonth() + 1)}-${pad(end.getDate())} ${clock(end)}`
  return { date, time }
}

/** 会员课表的余位列：有余位写「余 N」，已排课无余位是「已满」徽标，其他状态是破折号。 */
export function availabilityText(status: SessionStatus, availableCount: number): string {
  if (status !== 'scheduled') return '—'
  return availableCount > 0 ? `余 ${availableCount}` : '已满'
}

/** 教练课表的名额列：「已约数 / 容量」。 */
export function seatsText(occupiedCount: number, capacity: number): string {
  return `${occupiedCount} / ${capacity}`
}
