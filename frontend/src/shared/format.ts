function pad(value: number): string {
  return String(value).padStart(2, '0')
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
  return `${formatDate(date)} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/** 列表里的联系方式脱敏：11 位数字显示前 3 位和后 4 位，其他非空值只显示星号，未填写显示破折号。 */
export function maskPhone(phone: string | null): string {
  if (!phone) return '—'
  return /^\d{11}$/.test(phone) ? `${phone.slice(0, 3)}****${phone.slice(7)}` : '****'
}
