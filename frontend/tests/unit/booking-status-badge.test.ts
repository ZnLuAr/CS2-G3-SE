import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import BookingStatusBadge, { BOOKING_STATUS_LABELS, bookingStatusTone } from '../../src/features/reservations/components/BookingStatusBadge.vue'
import type { BookingStatus } from '../../src/features/reservations/api'

describe('预约状态徽标', () => {
  it.each([
    ['reserved', '已预约', 'badge badge-ok'],
    ['checked_in', '已签到', 'badge badge-ok'],
    ['completed', '已完成', 'badge badge-muted'],
    ['cancelled', '已取消', 'badge badge-off'],
    ['no_show', '缺席', 'badge badge-off'],
  ] as const)('状态 %s 显示「%s」并使用 %s 色调', (status, label, tone) => {
    const wrapper = mount(BookingStatusBadge, { props: { status } })
    expect(wrapper.text()).toBe(label)
    expect(wrapper.classes()).toEqual(tone.split(' '))
    expect(bookingStatusTone(status)).toBe(tone)
    expect(BOOKING_STATUS_LABELS[status]).toBe(label)
  })
})
