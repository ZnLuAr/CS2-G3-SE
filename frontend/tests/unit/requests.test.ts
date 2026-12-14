import { describe, expect, it } from 'vitest'
import { isRequestId, newRequestId } from '../../src/shared/requests'

const V4_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/

describe('请求编号', () => {
  it('每次生成不同的小写标准 UUID v4，版本位是 4、变体位是 RFC 4122 的 a/b/8/9', () => {
    const first = newRequestId()
    const second = newRequestId()
    expect(isRequestId(first)).toBe(true)
    expect(isRequestId(second)).toBe(true)
    expect(first).not.toBe(second)
    expect(first).toMatch(V4_PATTERN)
  })

  it('没有 crypto.randomUUID 时用 getRandomValues 按 v4 拼出同样格式的编号', () => {
    const original = Object.getOwnPropertyDescriptor(crypto, 'randomUUID')
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true, writable: true })
    try {
      const id = newRequestId()
      expect(isRequestId(id)).toBe(true)
      expect(id).toMatch(V4_PATTERN)
    } finally {
      if (original) Object.defineProperty(crypto, 'randomUUID', original)
    }
  })

  it.each([
    '550E8400-E29B-41D4-A716-446655440000',
    '{550e8400-e29b-41d4-a716-446655440000}',
    '245d76fe87de4b15b167d625353c90b2',
    '245d76fe-87de-4b15-b167-d625353c90',
    '',
    null,
    42,
  ])('只接受小写带短横线的标准 UUID：%s', value => {
    expect(isRequestId(value)).toBe(false)
  })
})
