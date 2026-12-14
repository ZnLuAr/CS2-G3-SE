import { isEntityId } from '../../../shared/api/types'
import type { EntryInput } from './api'

/** 判断待核实记录里冻结的输入是不是合法的入场登记输入（memberId 与三形来源各带编号）。 */
export function isEntryInput(value: unknown): value is EntryInput {
  if (!value || typeof value !== 'object') return false
  const input = value as Record<string, unknown>
  if (!isEntityId(input.memberId)) return false
  const source = input.source
  if (!source || typeof source !== 'object') return false
  const candidate = source as Record<string, unknown>
  if (candidate.kind === 'duration_gym_card' || candidate.kind === 'visit_gym_card') {
    return isEntityId(candidate.gymCardId)
  }
  if (candidate.kind === 'booking') return isEntityId(candidate.bookingId)
  return false
}
