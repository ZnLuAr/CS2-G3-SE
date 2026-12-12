/** 课次时长的上限（分钟），与后端校验一致。 */
export const MAX_SESSION_MINUTES = 150

const LOCAL_INPUT = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?(?:\.(\d{1,3}))?$/

function pad(value: number): string {
  return String(value).padStart(2, '0')
}

/**
 * 把日期时间输入框（datetime-local）的值按浏览器时区解析成时间，例如 2026-12-10T10:00。
 * 秒与毫秒可以省略；带上了也照原样解析，是不是整分钟由调用方判断。
 * 格式不对或不是真实日期时间（如 2026-02-31）时返回 null。
 */
export function parseLocalInput(value: string): Date | null {
  const match = LOCAL_INPUT.exec(value)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const hour = Number(match[4])
  const minute = Number(match[5])
  const second = Number(match[6] ?? 0)
  const millisecond = Number((match[7] ?? '').padEnd(3, '0'))
  const date = new Date(year, month - 1, day, hour, minute, second, millisecond)
  // new Date 会把 2026-02-31 这类不存在的日期顺延成下个月；逐项对一遍，对不上的按无效处理。
  const consistent = date.getFullYear() === year && date.getMonth() === month - 1 && date.getDate() === day
    && date.getHours() === hour && date.getMinutes() === minute && date.getSeconds() === second
    && date.getMilliseconds() === millisecond
  return consistent ? date : null
}

/** 把时间按浏览器时区写成日期时间输入框的值（到分钟）。 */
export function toLocalInput(date: Date): string {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}
