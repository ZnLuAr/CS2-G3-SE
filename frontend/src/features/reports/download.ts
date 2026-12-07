import { ApiError } from '../../shared/api/errors'
import type { ExportKind } from './api'

export const EXPORT_LABELS: Record<ExportKind, string> = {
  payments: '收款明细', revenue: '实收汇总', memberships: '会员与权益统计', sessions: '课次统计', coaches: '教练统计',
}

/**
 * 导出反馈：kind 记录是哪一种导出，提示显示在触发它的那个分区内；
 * 失败提示带标题（「导出××失败」），进行中与成功只有正文；下一次点击导出时整条清空。
 */
export interface ExportNotice {
  kind: ExportKind
  variant: 'ok' | 'warn' | 'err' | 'info'
  title?: string
  text: string
}

/** 响应头没有可用文件名时的本地回落名（与 Service 的文件名常量一致）。 */
export const FALLBACK_FILENAMES: Record<ExportKind, string> = {
  payments: 'payments.csv', revenue: 'revenue.csv', memberships: 'memberships.csv', sessions: 'sessions.csv', coaches: 'coaches.csv',
}

/** 用服务端文件名保存：建对象 URL，点一次隐藏的 <a download>，稍后释放 URL。 */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.rel = 'noopener'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

/** 导出失败的原因文案；login / exit / verify 由全局处理，这里仍给一句说明以防页面还没卸载。 */
export function exportFailureMessage(error: unknown): string {
  if (!(error instanceof ApiError)) return '下载失败，请稍后重试。'
  const { action, message, errorType } = error.payload
  if (errorType === 'TimeoutError') return '导出超时，请缩小日期范围后重试。'
  if (error.status === null) return '暂时无法连接服务，请检查网络后重试。'
  if (action === 'exit' || action === 'verify' || error.status >= 500) return '服务暂时不可用，请稍后重试。'
  return message
}
