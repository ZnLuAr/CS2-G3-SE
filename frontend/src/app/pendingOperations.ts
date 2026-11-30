import type { OperationSpecs } from '../shared/pendingCommands'
import { CREATE_MEMBER_PATH } from '../features/members/listQuery'
import { isMemberInput } from '../features/members/validation'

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
}

/** 当前路径是否是某个操作自己的处理页：处理页有待核实面板，外壳不再重复显示横幅。 */
export function isPendingHandler(path: string): boolean {
  return Object.values(pendingSpecs).some(spec => spec.path === path)
}
