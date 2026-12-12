import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia } from 'pinia'
import { ref } from 'vue'
import { isMemberInput } from '../../src/features/members/validation'
import { isSessionCancelInput, isSessionCreateInput } from '../../src/features/courses/scheduling/api'
import { isFaultReportInput } from '../../src/features/equipment/validation'
import { isEntryInput } from '../../src/features/sales/entries/validation'
import { isGymCardSaleInput, isLessonPackageSaleInput } from '../../src/features/sales/validation'
import { isBookingCancelInput, isBookingInput } from '../../src/features/reservations/validation'
import {
  createPendingCommandsStore, parsePendingKey, pendingKey, usePendingCommands, type OperationSpecs, type PendingCommand,
} from '../../src/shared/pendingCommands'

// 记录读写用 jsdom 的 sessionStorage；每个用例开始前清空。销售、预约、候补与排课各项只用到形状校验，说明字段留空。
const SPECS: OperationSpecs = {
  create_member: { validate: isMemberInput, label: '建档结果待核实', describe: () => '', path: '/front/members/new' },
  register_entry: { validate: isEntryInput, label: '入场登记结果待核实', describe: () => '', path: '/front/entries' },
  create_session: { validate: isSessionCreateInput, label: '排课结果待核实', describe: () => '', path: '/admin/sessions' },
  cancel_session: { validate: isSessionCancelInput, label: '取消课次结果待核实', describe: () => '', path: '/admin/sessions' },
  report_fault: { validate: isFaultReportInput, label: '报修结果待核实', describe: () => '', path: '/equipment/:equipmentId/fault-report' },
  sell_gym_card: { validate: isGymCardSaleInput, label: '售卡结果待核实', describe: () => '', path: '/front/sales' },
  sell_lesson_package: { validate: isLessonPackageSaleInput, label: '售课包结果待核实', describe: () => '', path: '/front/sales' },
  book: { validate: isBookingInput, label: '预约结果待核实', describe: () => '', path: '/bookings' },
  cancel_booking: { validate: isBookingCancelInput, label: '取消预约结果待核实', describe: () => '', path: '/bookings' },
  join_waitlist: { validate: isBookingInput, label: '候补结果待核实', describe: () => '', path: '/waitlist' },
}
const ID_A = '550e8400-e29b-41d4-a716-446655440000'
const ID_B = '0b1e8a5e-6f1d-4d2b-9c3a-7e5f1a2b3c4d'
const [ID_C, ID_D, ID_E, ID_F, ID_G] = [
  '3f2a9c1e-5b7d-4e8f-9a0b-1c2d3e4f5a6b', '7a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d', '9c8b7a6d-5e4f-4a3b-9c1d-0e2f3a4b5c6d',
  '1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d', '2b3c4d5e-6f7a-4b8c-9d0e-1f2a3b4c5d6e',
]
const INPUT: Record<string, unknown> = { name: '顾清言', phone: '13800000001' }
const RECORD_A: PendingCommand = { requestId: ID_A, operation: 'create_member', input: INPUT, savedAt: '2026-11-27T06:32:00.000Z' }
const RECORD_B: PendingCommand = { requestId: ID_B, operation: 'create_member', input: { name: '沈一心', phone: null }, savedAt: '2026-11-27T06:40:00.000Z' }

function createStore(storage: Storage = sessionStorage) {
  return createPendingCommandsStore({ storage, specs: SPECS })(createPinia())
}

/** 只实现 Storage 接口，可按需让某个方法抛错。 */
function fakeStorage(overrides: Partial<Storage> = {}): Storage {
  const map = new Map<string, string>()
  const base: Storage = {
    get length() { return map.size },
    key: index => [...map.keys()][index] ?? null,
    getItem: key => map.get(key) ?? null,
    setItem: (key, value) => { map.set(key, value) },
    removeItem: key => { map.delete(key) },
    clear: () => { map.clear() },
  }
  return Object.assign(base, overrides)
}

beforeEach(() => sessionStorage.clear())

describe('待核实记录的键名', () => {
  it('键名由前缀、账号、操作名与请求编号组成，能原样解析回来', () => {
    const key = pendingKey('3', RECORD_A)
    expect(key).toBe(`gym.pending.3.create_member.${ID_A}`)
    expect(parsePendingKey(key)).toEqual({ owner: '3', operation: 'create_member', requestId: ID_A })
  })

  it.each([
    'gym.session.3',
    'gym.pending.03.create_member.' + ID_A,
    'gym.pending.3.void_gym_card.' + ID_A,
    'gym.pending.3.create_member.' + ID_A.toUpperCase(),
    'gym.pending.3.create_member.{' + ID_A + '}',
    'gym.pending.3.create_member.' + ID_A + '.extra',
    'gym.pending..create_member.' + ID_A,
  ])('形状不符的键被忽略：%s', key => {
    expect(parsePendingKey(key)).toBeNull()
  })
})

describe('待核实记录存储（sessionStorage）', () => {
  it('创建时读入存储里的记录，按账号分开列出，别的账号看不到', () => {
    sessionStorage.setItem(pendingKey('3', RECORD_A), JSON.stringify(RECORD_A))
    sessionStorage.setItem(pendingKey('4', RECORD_B), JSON.stringify(RECORD_B))
    const store = createStore()
    expect(store.listFor('3')).toEqual([RECORD_A])
    expect(store.listFor('4')).toEqual([RECORD_B])
    expect(store.listFor('5')).toEqual([])
  })

  it('损坏的记录被忽略：坏 JSON、与键不符的编号或操作名、输入形状不对、时间不可解析', () => {
    const bad: Record<string, string> = {
      [pendingKey('3', RECORD_A)]: '{not json',
      ['gym.pending.3.create_member.' + ID_B]: JSON.stringify({ ...RECORD_B, requestId: ID_A }),
      ['gym.pending.3.create_member.' + ID_C]: JSON.stringify({ ...RECORD_A, operation: 'sell_gym_card' }),
      ['gym.pending.3.create_member.' + ID_D]: JSON.stringify({ ...RECORD_A, requestId: ID_D, input: { name: 42 } }),
      ['gym.pending.3.create_member.' + ID_E]: JSON.stringify({ ...RECORD_A, requestId: ID_E, input: { name: '顾清言', phone: 'x'.repeat(33) } }),
      ['gym.pending.3.create_member.' + ID_F]: JSON.stringify({ ...RECORD_A, requestId: ID_F, savedAt: '昨天' }),
      ['gym.pending.3.create_member.' + ID_G]: JSON.stringify({ ...RECORD_A, requestId: ID_G, input: null }),
    }
    for (const [key, value] of Object.entries(bad)) sessionStorage.setItem(key, value)
    const store = createStore()
    expect(store.listFor('3')).toEqual([])
  })

  it('保存先写存储再更新内存，清除同时清掉两处', () => {
    const store = createStore()
    store.save('3', RECORD_A)
    expect(sessionStorage.getItem(pendingKey('3', RECORD_A))).toBe(JSON.stringify(RECORD_A))
    expect(store.listFor('3')).toEqual([RECORD_A])
    store.remove('3', RECORD_A)
    expect(sessionStorage.getItem(pendingKey('3', RECORD_A))).toBeNull()
    expect(store.listFor('3')).toEqual([])
  })

  it('保存时存储抛出的异常原样向上传，内存里不留下记录', () => {
    const store = createStore(fakeStorage({ setItem: () => { throw new DOMException('QuotaExceededError') } }))
    expect(() => store.save('3', RECORD_A)).toThrow('QuotaExceededError')
    expect(store.listFor('3')).toEqual([])
  })

  it('清除时存储抛错不中断，内存里的记录照常清掉', () => {
    const store = createStore(fakeStorage({ removeItem: () => { throw new DOMException('SecurityError') } }))
    store.save('3', RECORD_A)
    expect(() => store.remove('3', RECORD_A)).not.toThrow()
    expect(store.listFor('3')).toEqual([])
  })

  it('同一账号的记录按保存时间升序，最旧的排前面', () => {
    const store = createStore()
    store.save('3', RECORD_B)
    store.save('3', RECORD_A)
    expect(store.listFor('3').map(record => record.requestId)).toEqual([ID_A, ID_B])
  })

  it('usePendingCommands 随账号切换列出对应账号的记录', () => {
    const store = createStore()
    store.save('3', RECORD_A)
    store.save('4', RECORD_B)
    const owner = ref('3')
    const pending = usePendingCommands(store, () => owner.value)
    expect(pending.value).toEqual([RECORD_A])
    owner.value = '4'
    expect(pending.value).toEqual([RECORD_B])
  })
})

describe('排课与取消课次的待核实记录', () => {
  const SESSION_INPUT = { courseId: '21', coachId: '13', roomId: '4', startsAt: '2099-01-05T02:00:00.000Z', endsAt: '2099-01-05T03:00:00.000Z' }
  const CREATE_SESSION: PendingCommand = { requestId: ID_A, operation: 'create_session', input: SESSION_INPUT, savedAt: '2026-12-08T06:32:00.000Z' }
  const CANCEL_SESSION: PendingCommand = { requestId: ID_B, operation: 'cancel_session', input: { sessionId: '9001' }, savedAt: '2026-12-08T06:40:00.000Z' }

  it('排课记录按账号存取，键名里的操作名能解析回来', () => {
    const store = createStore()
    store.save('4', CREATE_SESSION)
    expect(sessionStorage.getItem(pendingKey('4', CREATE_SESSION))).toBe(JSON.stringify(CREATE_SESSION))
    expect(parsePendingKey(pendingKey('4', CREATE_SESSION))).toEqual({ owner: '4', operation: 'create_session', requestId: ID_A })
    expect(parsePendingKey(pendingKey('4', CANCEL_SESSION))).toEqual({ owner: '4', operation: 'cancel_session', requestId: ID_B })
    expect(store.listFor('4')).toEqual([CREATE_SESSION])
    expect(store.listFor('3')).toEqual([])
  })

  it('刷新后读回排课与取消课次的记录；起止时间不带时区、开始不早于结束或课次编号不合法的记录丢弃', () => {
    for (const record of [CREATE_SESSION, CANCEL_SESSION]) sessionStorage.setItem(pendingKey('4', record), JSON.stringify(record))
    const broken: Record<string, string> = {
      ['gym.pending.4.create_session.' + ID_C]: JSON.stringify({ ...CREATE_SESSION, requestId: ID_C, input: { ...SESSION_INPUT, startsAt: '2099-01-05T10:00:00' } }),
      ['gym.pending.4.create_session.' + ID_D]: JSON.stringify({ ...CREATE_SESSION, requestId: ID_D, input: { ...SESSION_INPUT, endsAt: SESSION_INPUT.startsAt } }),
      ['gym.pending.4.create_session.' + ID_E]: JSON.stringify({ ...CREATE_SESSION, requestId: ID_E, input: { ...SESSION_INPUT, coachId: 13 } }),
      ['gym.pending.4.cancel_session.' + ID_F]: JSON.stringify({ ...CANCEL_SESSION, requestId: ID_F, input: { sessionId: '09001' } }),
    }
    for (const [key, value] of Object.entries(broken)) sessionStorage.setItem(key, value)
    expect(createStore().listFor('4')).toEqual([CREATE_SESSION, CANCEL_SESSION])
  })
})
