import type { MembershipStatsView, PaymentMethod, SaleKind, SessionReportStatus } from './api'

export const SALE_KIND_LABELS: Record<SaleKind, string> = { gym_card: '健身房卡', lesson_package: '私教课包' }
export const SESSION_STATUS_LABELS: Record<SessionReportStatus, string> = {
  scheduled: '已排课', completed: '已完成', cancelled: '已取消',
}
/** 预留：导出收款明细的 method 参数可用，但本页不放控件。 */
export const PAYMENT_METHOD_LABELS: Record<PaymentMethod, string> = { cash: '现金', card: '刷卡', transfer: '转账' }

/** 金额 "12345.00" → "12,345.00"；不是两位小数字符串时原样返回。纯字符串处理，不经过浮点。 */
export function formatAmount(value: string): string {
  if (!/^-?\d+\.\d{2}$/.test(value)) return value
  const [whole, decimal] = value.split('.')
  const sign = whole!.startsWith('-') ? '-' : ''
  const digits = sign ? whole!.slice(1) : whole!
  const grouped = digits.replace(/\B(?=(\d{3})+(?!\d))/g, ',')
  return `${sign}${grouped}.${decimal}`
}

/** 比率 "0.8333" → "83.33%"；null 或形状不符 → "—"。小数点右移两位，不做浮点运算。 */
export function formatRate(value: string | null): string {
  if (value === null || !/^\d\.\d{4}$/.test(value)) return '—'
  // 比率乘 100 等于小数点右移两位："08333" → 整数 "083"、小数 "33"；整数部分去掉前导零，全零显示 0。
  const digits = value.replace('.', '')
  const integer = digits.slice(0, -2).replace(/^0+/, '') || '0'
  return `${integer}.${digits.slice(-2)}%`
}

/** 千分位整数（到课人次、笔数可能上千）；非有限数返回 '0'。 */
export function formatCount(value: number): string {
  if (!Number.isFinite(value)) return '0'
  return String(Math.trunc(value)).replace(/\B(?=(\d{3})+(?!\d))/g, ',')
}

/** 权益统计的三组指标：键是 MembershipStatsView 的字段名，值是页面用的中文说法（与 CLI formatters 一致）。 */
export const ENTITLEMENT_GROUPS: ReadonlyArray<{ title: string; entries: ReadonlyArray<[keyof MembershipStatsView, string]> }> = [
  {
    title: '会员档案',
    entries: [
      ['activeMemberProfiles', '有效会员档案'],
      ['archivedMemberProfiles', '已归档会员档案'],
    ],
  },
  {
    title: '健身房卡',
    entries: [
      ['validDurationGymCardCount', '有效期限卡'],
      ['usableVisitGymCardCount', '可用入场次卡'],
      ['membersWithGymAccess', '有门禁资格的会员'],
      ['futureDurationGymCards', '未生效期限卡'],
      ['expiredDurationGymCards', '过期期限卡'],
      ['exhaustedVisitGymCards', '用尽入场次卡'],
      ['voidGymCards', '作废健身房卡'],
      ['remainingVisitEntries', '剩余入场次数'],
    ],
  },
  {
    title: '私教课包',
    entries: [
      ['activeLessonPackageCount', '有效私教课包'],
      ['futureLessonPackages', '未生效课包'],
      ['expiredLessonPackages', '过期课包'],
      ['voidLessonPackages', '作废课包'],
      ['exhaustedLessonPackages', '用尽课包'],
      ['remainingLessons', '剩余课节'],
      ['availableLessons', '可用课节'],
      ['reservedLessons', '已预约课节'],
    ],
  },
]
