import { inject, type InjectionKey } from 'vue'
import type { ApiClient } from '../../shared/api/client'
import type { EntityId, Page } from '../../shared/api/types'

export type SaleKind = 'gym_card' | 'lesson_package'
export type SessionReportStatus = 'scheduled' | 'completed' | 'cancelled'
export type PaymentMethod = 'cash' | 'card' | 'transfer'

/** 合同 13.8.1 各 View 的 HTTP 表示（camelCase）；金额是两位小数字符串，时间是带时区的 ISO 字符串。 */
export interface RevenueView {
  window: { start: string; end: string }
  totalPaymentCount: number
  totalAmount: string
  /** 固定两项，顺序 gym_card、lesson_package；无数据的分类笔数为 0、金额 "0.00"。 */
  breakdowns: RevenueBreakdownView[]
}
export interface RevenueBreakdownView { saleKind: SaleKind; paymentCount: number; totalAmount: string }

/** 会员与权益统计快照；asOf 带时区，businessDate 是服务端按门店时区算出的日期。 */
export interface MembershipStatsView {
  asOf: string
  businessDate: string
  activeMemberProfiles: number
  archivedMemberProfiles: number
  validDurationGymCardCount: number
  usableVisitGymCardCount: number
  membersWithGymAccess: number
  futureDurationGymCards: number
  expiredDurationGymCards: number
  exhaustedVisitGymCards: number
  voidGymCards: number
  remainingVisitEntries: number
  activeLessonPackageCount: number
  futureLessonPackages: number
  expiredLessonPackages: number
  voidLessonPackages: number
  exhaustedLessonPackages: number
  remainingLessons: number
  availableLessons: number
  reservedLessons: number
}

/** 单节私教课的预约与到课统计；attendanceRate 是 4 位小数比率字符串，不能计算时为 null。 */
export interface SessionStatsView {
  sessionId: EntityId
  startsAt: string
  reservedCount: number
  checkedInCount: number
  completedCount: number
  noShowCount: number
  cancelledCount: number
  attendanceRate: string | null
}

export interface CoachStatsView {
  coachId: EntityId
  coachName: string
  completedSessions: number
  attendedMembers: number
}

/** 日期窗口参数：门店时区的半开日期区间 [start, end)。 */
export interface ReportWindowParams { start: string; end: string }
export type RevenueParams = ReportWindowParams
export interface SessionStatsParams extends Partial<ReportWindowParams> {
  kind?: 'private'
  coachId?: EntityId
  roomId?: EntityId
  status?: SessionReportStatus
  page: number
  pageSize: number
}
export interface CoachStatsParams extends ReportWindowParams { page: number; pageSize: number }
export type ExportKind = 'payments' | 'revenue' | 'memberships' | 'sessions' | 'coaches'

/** 导出参数：不带分页；未填写的筛选不发。接口查询串要求字符串值，所以这里不加索引签名之外的字段类型。 */
export type ExportParams = Partial<ReportWindowParams> & {
  memberId?: EntityId
  method?: PaymentMethod
  coachId?: EntityId
  roomId?: EntityId
  status?: SessionReportStatus
}

export function createReportsApi(client: ApiClient) {
  return {
    /** 四个读取接口的 signal 都是 TanStack Query 给的中止信号：查询键变化或离开页面时旧请求不再占着连接。 */
    getRevenue: (params: RevenueParams, signal?: AbortSignal) =>
      client.request<RevenueView>({ method: 'GET', url: '/reports/revenue', params, signal }),
    getMembershipStats: (signal?: AbortSignal) =>
      client.request<MembershipStatsView>({ method: 'GET', url: '/reports/entitlements', signal }),
    getSessionStats: (params: SessionStatsParams, signal?: AbortSignal) =>
      client.request<Page<SessionStatsView>>({ method: 'GET', url: '/reports/sessions', params, signal }),
    getCoachStats: (params: CoachStatsParams, signal?: AbortSignal) =>
      client.request<Page<CoachStatsView>>({ method: 'GET', url: '/reports/coaches', params, signal }),
    /** 五类 CSV 下载共用一个入口；错误已映射成 ApiError，文件名从响应头读出。导出不接取消信号：离开页面后文件仍应保存。 */
    exportCsv: (kind: ExportKind, params: ExportParams) =>
      client.download({ url: `/export/${kind}`, params }),
  }
}

export type ReportsApi = ReturnType<typeof createReportsApi>
export const reportsApiKey: InjectionKey<ReportsApi> = Symbol('reportsApi')

export function useReportsApi(): ReportsApi {
  const api = inject(reportsApiKey)
  if (!api) throw new Error('报表 API 尚未装配')
  return api
}
