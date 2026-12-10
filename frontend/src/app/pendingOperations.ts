import type { RouteLocationNormalizedLoaded } from 'vue-router'
import type { OperationSpecs } from '../shared/pendingCommands'
import { CREATE_MEMBER_PATH } from '../features/members/listQuery'
import { isMemberInput } from '../features/members/validation'
import { FAULT_REPORT_PATH, faultReportPath, truncateCodePoints } from '../features/equipment/listQuery'
import { isFaultReportInput } from '../features/equipment/validation'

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
}

/**
 * 当前路由是否是某个操作自己的处理页：处理页有待核实面板，外壳不再重复显示横幅。
 * 按路由记录比较，不比较地址栏字符串：记录的 path 是注册时的模式（不带尾斜杠），地址写成 /front/members/new/ 时同样能对上。
 */
export function isPendingHandler(route: Pick<RouteLocationNormalizedLoaded, 'matched'>): boolean {
  const leaf = route.matched[route.matched.length - 1]
  return leaf !== undefined && Object.values(pendingSpecs).some(spec => spec.path === leaf.path)
}
