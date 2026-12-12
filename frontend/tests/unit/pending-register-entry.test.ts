import { beforeEach, describe, expect, it } from 'vitest'
import { pendingSpecs } from '../../src/app/pendingOperations'
import { OPERATIONS, parsePendingKey, pendingKey, type PendingCommand } from '../../src/shared/pendingCommands'
import { isEntryInput } from '../../src/features/sales/entries/validation'
import { ENTRY_REGISTER_PATH } from '../../src/features/sales/entries/routes'

const REQUEST_ID = '550e8400-e29b-41d4-a716-446655440000'
const RECORD: PendingCommand = {
  requestId: REQUEST_ID, operation: 'register_entry',
  input: { memberId: '12', source: { kind: 'visit_gym_card', gymCardId: '32' } },
  savedAt: '2026-12-10T01:20:00.000Z',
}

beforeEach(() => sessionStorage.clear())

describe('入场登记的待核实登记', () => {
  it('操作名单包含 register_entry，且每个操作名都有规格登记', () => {
    expect(OPERATIONS).toContain('register_entry')
    for (const name of OPERATIONS) expect(pendingSpecs[name]).toBeDefined()
  })

  it('isEntryInput 三形来源都通过，缺编号、未知判别键或会员编号非法时不通过', () => {
    expect(isEntryInput({ memberId: '12', source: { kind: 'duration_gym_card', gymCardId: '31' } })).toBe(true)
    expect(isEntryInput({ memberId: '12', source: { kind: 'visit_gym_card', gymCardId: '32' } })).toBe(true)
    expect(isEntryInput({ memberId: '12', source: { kind: 'booking', bookingId: '71' } })).toBe(true)
    const bad = [
      null, {}, { memberId: '12' }, { memberId: '012', source: { kind: 'booking', bookingId: '71' } },
      { memberId: '12', source: { kind: 'voucher', gymCardId: '31' } },
      { memberId: '12', source: { kind: 'booking' } },
      { memberId: '12', source: { kind: 'visit_gym_card', gymCardId: 'x' } },
    ]
    for (const value of bad) expect(isEntryInput(value), JSON.stringify(value)).toBe(false)
  })

  it('规格校验通过待核实的入场输入，横幅说明会员编号并指向入场页', () => {
    const spec = pendingSpecs.register_entry
    expect(spec.validate(RECORD.input)).toBe(true)
    expect(spec.validate({ memberId: '12' })).toBe(false)
    expect(spec.label).toBe('入场登记结果待核实')
    expect(spec.describe(RECORD.input)).toBe('会员 12')
    expect(spec.path).toBe(ENTRY_REGISTER_PATH)
    expect(spec.path).toBe('/front/entries')
  })

  it('入场记录的键能通过解析：操作名在名单里、编号是标准 UUID', () => {
    const key = pendingKey('3', RECORD)
    expect(key).toBe(`gym.pending.3.register_entry.${REQUEST_ID}`)
    expect(parsePendingKey(key)).toEqual({ owner: '3', operation: 'register_entry', requestId: REQUEST_ID })
  })
})
