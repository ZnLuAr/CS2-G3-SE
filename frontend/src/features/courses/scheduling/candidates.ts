import { useQuery } from '@tanstack/vue-query'
import { useAppContext } from '../../../app/context'
import type { EntityId } from '../../../shared/api/types'
import { invalidScheduleResponse, isCoachOptionPage, isCourseTemplatePage, isRoomOptionPage, useSchedulingApi, type CoachOptionView, type CourseTemplateView, type RoomOptionView } from './api'

/** 下拉里的一个候选：id 是提交用的编号，label 是「名称（编号）」。 */
export interface CandidateOption {
  id: EntityId
  label: string
}

export function toCandidateOption(item: { id: EntityId; name: string }): CandidateOption {
  return { id: item.id, label: `${item.name}（${item.id}）` }
}

/**
 * 创建课次表单与排课筛选共用的三个候选列表：课程模板、教练、场地。各查一次，按当前账号缓存；
 * 页面与表单各自调用时命中同一份缓存，不会重复请求。
 * 响应体先过形状校验，不过就按读取失败处理（字段下方给重试）。
 */
export function useSchedulingCandidates() {
  const api = useSchedulingApi()
  // 查询键带上当前账号：切换账号后不把上一个账号看到的候选留给下一个。
  const owner = useAppContext().auth.actor?.accountId ?? 'anonymous'
  const courses = useQuery({
    queryKey: ['schedulingCandidates', owner, 'courses'],
    queryFn: async ({ signal }): Promise<CourseTemplateView[]> => {
      const page = await api.listCourseTemplates(signal)
      if (!isCourseTemplatePage(page)) throw invalidScheduleResponse('课程模板数据')
      // 只有私教课模板能排课，与后端「课程类型不支持排课」同一口径。
      return page.items.filter(item => item.kind === 'private')
    },
  })
  const coaches = useQuery({
    queryKey: ['schedulingCandidates', owner, 'coaches'],
    queryFn: async ({ signal }): Promise<CoachOptionView[]> => {
      const page = await api.listCoaches(signal)
      if (!isCoachOptionPage(page)) throw invalidScheduleResponse('教练数据')
      return page.items
    },
  })
  const rooms = useQuery({
    queryKey: ['schedulingCandidates', owner, 'rooms'],
    queryFn: async ({ signal }): Promise<RoomOptionView[]> => {
      const page = await api.listRooms(signal)
      if (!isRoomOptionPage(page)) throw invalidScheduleResponse('场地数据')
      return page.items
    },
  })
  return { courses, coaches, rooms }
}

export type SchedulingCandidates = ReturnType<typeof useSchedulingCandidates>
