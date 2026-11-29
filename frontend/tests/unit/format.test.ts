import { describe, expect, it } from 'vitest'
import { formatDate, formatDateTime, maskPhone } from '../../src/shared/format'

describe('列表脱敏与时间格式', () => {
  it('11 位手机号只显示前 3 位和后 4 位，其他非空值只显示星号，未填写显示破折号', () => {
    expect(maskPhone('18212340014')).toBe('182****0014')
    expect(maskPhone('0591-8800')).toBe('****')
    expect(maskPhone('1234567890123')).toBe('****')
    expect(maskPhone(null)).toBe('—')
  })

  it('时间按浏览器时区显示到分钟，无效值显示空串', () => {
    // 不带时区的时间按本地时间解析，格式化结果与所在时区无关。
    expect(formatDateTime('2026-10-19T09:05:00')).toBe('2026-10-19 09:05')
    expect(formatDate('2026-10-19T09:05:00')).toBe('2026-10-19')
    const utc = new Date('2026-10-19T02:00:00Z')
    const pad = (value: number) => String(value).padStart(2, '0')
    expect(formatDateTime('2026-10-19T02:00:00Z')).toBe(
      `${utc.getFullYear()}-${pad(utc.getMonth() + 1)}-${pad(utc.getDate())} ${pad(utc.getHours())}:${pad(utc.getMinutes())}`,
    )
    expect(formatDateTime('not-a-date')).toBe('')
    expect(formatDateTime(null)).toBe('')
    expect(formatDateTime(undefined)).toBe('')
  })
})
