import { inject, type InjectionKey, type Ref } from 'vue'
import type { AuthStore } from '../features/auth/store'
import type { OperationSpecs, PendingCommandsStore } from '../shared/pendingCommands'

export interface AppContext {
  auth: AuthStore
  fatalMessage: Ref<string | null>
  /** 当前标签页的待核实命令记录（按账号隔离，存 sessionStorage）。 */
  pendingCommands: PendingCommandsStore
  /** 各可核实操作在前端的登记：横幅据此说明是哪笔业务并给出处理页。 */
  pendingSpecs: OperationSpecs
}
export const appContextKey: InjectionKey<AppContext> = Symbol('appContext')
export function useAppContext(): AppContext {
  const context = inject(appContextKey)
  if (!context) throw new Error('应用上下文尚未装配')
  return context
}
