function pad(value: number): string {
  return String(value).padStart(2, '0')
}

function clock(date: Date): string {
  return `${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 合同里的时间带时区（ISO 8601）；按浏览器时区显示为 YYYY-MM-DD，无效值返回空串。 */
export function formatDate(value: string | Date): string {
  const date = typeof value === 'string' ? new Date(value) : value
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`
}

/** 按浏览器时区显示为 YYYY-MM-DD HH:mm，无效值返回空串。 */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${formatDate(date)} ${clock(date)}`
}

/** 空间紧张处（如待核实横幅）用的短时间：按浏览器时区显示为 MM-DD HH:mm，无效值返回空串。 */
export function formatShortDateTime(value: string | null | undefined): string {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${clock(date)}`
}

/** 列表里的联系方式脱敏：11 位数字显示前 3 位和后 4 位，其他非空值只显示星号，未填写显示破折号。 */
export function maskPhone(phone: string | null): string {
  if (!phone) return '—'
  return /^\d{11}$/.test(phone) ? `${phone.slice(0, 3)}****${phone.slice(7)}` : '****'
}

/** 按 Unicode 码点截断字符串（不按 UTF-16 单元）：搜索关键字超长时在发请求前截断。 */
export function truncateCodePoints(value: string, limit: number): string {
  return Array.from(value).slice(0, limit).join('')
}
