import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { isEntityId } from './api/types'
import { isRequestId } from './requests'

/**
 * 支持请求结果核实的命令名（前端合同第 4 节的固定操作名）。
 * 其余命令随各自功能接入时在这里加一项，并在应用装配处登记对应的 OperationSpec。
 */
export const OPERATIONS = ['create_member', 'create_session', 'cancel_session', 'register_entry', 'report_fault', 'sell_gym_card', 'sell_lesson_package', 'book', 'cancel_booking', 'join_waitlist'] as const
export type OperationName = (typeof OPERATIONS)[number]

/** 发送前保存的待核实记录：请求编号、操作名、冻结的规范化输入与保存时间。 */
export interface PendingCommand<TInput = unknown> {
  requestId: string
  operation: OperationName
  input: TInput
  savedAt: string
}

/**
 * 一个操作在前端的登记。读回记录时用 validate 校验输入形状，不合法的记录丢弃；
 * 横幅用 label 与 describe 说明是哪笔业务，path 是「去处理」跳转的处理页。
 * 处理页路径带参数的操作另用 href 按记录里的输入拼出具体地址，没登记时用 path。
 */
export interface OperationSpec {
  validate: (input: unknown) => boolean
  label: string
  describe: (input: unknown) => string
  path: string
  href?: (input: unknown) => string
}

/** 每个操作名都要有登记：给 OPERATIONS 加名字时，缺少登记的装配代码过不了类型检查。 */
export type OperationSpecs = { [K in OperationName]: OperationSpec }

/** 记录按登录账号隔离：键里带账号，别的账号读不到。 */
export const PENDING_PREFIX = 'gym.pending.'

export interface PendingKeyParts {
  owner: string
  operation: OperationName
  requestId: string
}

export function pendingKey(owner: string, record: Pick<PendingCommand, 'operation' | 'requestId'>): string {
  return `${PENDING_PREFIX}${owner}.${record.operation}.${record.requestId}`
}

/** 从存储键名还原账号、操作名与请求编号；形状不符（含被手改的键）返回 null。 */
export function parsePendingKey(key: string): PendingKeyParts | null {
  if (!key.startsWith(PENDING_PREFIX)) return null
  const parts = key.slice(PENDING_PREFIX.length).split('.')
  const [owner, operation, requestId] = parts
  if (parts.length !== 3 || !owner || !isEntityId(owner)) return null
  if (!operation || !(OPERATIONS as readonly string[]).includes(operation)) return null
  if (!requestId || !isRequestId(requestId)) return null
  return { owner, operation: operation as OperationName, requestId }
}

/** 读回一条记录：JSON、编号与操作名要和键一致，savedAt 可解析，输入形状过该操作的校验；任何一项不符都返回 null。 */
function parseRecord(raw: string, key: PendingKeyParts, specs: OperationSpecs): PendingCommand | null {
  let data: unknown
  try {
    data = JSON.parse(raw)
  } catch {
    return null
  }
  if (!data || typeof data !== 'object') return null
  const record = data as Record<string, unknown>
  if (record.requestId !== key.requestId || record.operation !== key.operation) return null
  if (!record.input || typeof record.input !== 'object' || !specs[key.operation].validate(record.input)) return null
  if (typeof record.savedAt !== 'string' || !Number.isFinite(Date.parse(record.savedAt))) return null
  return { requestId: key.requestId, operation: key.operation, input: record.input, savedAt: record.savedAt }
}

function sameCommand(left: Pick<PendingCommand, 'operation' | 'requestId'>, right: Pick<PendingCommand, 'operation' | 'requestId'>): boolean {
  return left.operation === right.operation && left.requestId === right.requestId
}

/** 保存时间升序（最旧的先处理），同一毫秒按请求编号排，保证顺序稳定。 */
function bySavedAt(first: PendingCommand, second: PendingCommand): number {
  return Date.parse(first.savedAt) - Date.parse(second.savedAt) || first.requestId.localeCompare(second.requestId)
}

export type PendingCommandsStore = ReturnType<ReturnType<typeof createPendingCommandsStore>>

/**
 * 待核实记录的读写：创建时把 sessionStorage 里的记录全部读入内存，之后的保存与清除同时写存储和内存，
 * 横幅与页面读同一份响应式状态。保存时存储抛出的异常原样交给调用方（建档页据此提示恢复浏览器存储）。
 */
export function createPendingCommandsStore(deps: { storage: Storage; specs: OperationSpecs }) {
  return defineStore('pendingCommands', () => {
    const records = ref<Readonly<Record<string, readonly PendingCommand[]>>>({})

    function load(): void {
      const grouped: Record<string, PendingCommand[]> = {}
      try {
        for (let index = 0; index < deps.storage.length; index += 1) {
          const key = deps.storage.key(index)
          const parts = key ? parsePendingKey(key) : null
          if (!key || !parts) continue
          const record = parseRecord(deps.storage.getItem(key) ?? '', parts, deps.specs)
          if (record) (grouped[parts.owner] ??= []).push(record)
        }
      } catch {
        // 存储被禁用时读不到任何记录；之后的保存会失败并由页面提示。
      }
      records.value = grouped
    }
    load()

    /** 某个账号的记录，按保存时间升序。 */
    function listFor(owner: string): readonly PendingCommand[] {
      return [...(records.value[owner] ?? [])].sort(bySavedAt)
    }

    function save(owner: string, record: PendingCommand): void {
      deps.storage.setItem(pendingKey(owner, record), JSON.stringify(record))
      const rest = listFor(owner).filter(item => !sameCommand(item, record))
      records.value = { ...records.value, [owner]: [...rest, record] }
    }

    function remove(owner: string, record: Pick<PendingCommand, 'operation' | 'requestId'>): void {
      try {
        deps.storage.removeItem(pendingKey(owner, record))
      } catch {
        // 存储不可用时至少把内存里的记录清掉。
      }
      records.value = { ...records.value, [owner]: listFor(owner).filter(item => !sameCommand(item, record)) }
    }

    return { records, listFor, save, remove }
  })
}

/** 当前账号的待核实记录；账号变化（切换账号）时自动换成新账号的记录。 */
export function usePendingCommands(store: PendingCommandsStore, owner: () => string) {
  return computed(() => store.listFor(owner()))
}
