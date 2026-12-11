import { computed, ref } from 'vue'
import type { ComputedRef, Ref } from 'vue'
import { isUnknownOutcome, loadFailureMessage } from '../../../shared/api/errors'

/**
 * 权益详情页的作废结果口径，健身卡与课包两页共用：固定结论（成功或拒绝原因）优先，
 * 结果未知期间提示随当前详情状态计算；「重新核实」只重读详情，不再提交作废。
 * 两页只差对象称呼（这张卡 / 这个课包）与各自的请求、缓存键。
 */

/** 后端 409 的拒绝原因句末不一定带句号，提示条里补齐再显示。 */
export function withPeriod(text: string): string {
  return /[。．.!！?？]$/.test(text) ? text : `${text}。`
}

/** 作废结果提示条的形状：variant 对应提示条的语义色。 */
export interface VoidNotice {
  variant: 'ok' | 'warn' | 'err'
  text: string
}

export interface VoidOutcomeOptions {
  /** 单个对象的称呼（「这张卡」「这个课包」），用于结果未知期间的提示。 */
  noun: string
  /** 当前详情读数；undefined 表示暂时读不到。 */
  view: ComputedRef<{ status: string } | undefined>
  isError: Ref<boolean> | ComputedRef<boolean>
  /** 发出作废请求并返回响应；由页面闭包提供（各自的接口与目标编号）。 */
  submit: () => Promise<unknown>
  /** 响应通过形状校验后写缓存、失效列表并返回 true；形状不对返回 false，转重读核实。 */
  applySuccess: (outcome: unknown) => boolean
  /** 重读详情；直接传页面的详情查询 refetch。 */
  refetch: () => Promise<unknown>
}

export function useVoidOutcome(options: VoidOutcomeOptions) {
  /** 作废请求在途：确认后到响应回来之前按钮禁用，防止同一条破坏性请求被重复发出。 */
  const voidInFlight = ref(false)
  /** 有一次作废的结果未知：提示随当前详情状态计算，直到读到「已作废」或换页。 */
  const voidUncertain = ref(false)
  const voidNotice = ref<VoidNotice | null>(null)

  /** 页面上显示的作废提示：固定的结论优先；结果未知期间按当前详情状态计算，详情读不到时保留待核实说明。 */
  const voidOutcomeNotice = computed<VoidNotice | null>(() => {
    if (voidNotice.value) return voidNotice.value
    if (!voidUncertain.value) return null
    if (options.view.value?.status === 'void') return { variant: 'ok', text: '已作废。' }
    if (options.isError.value) return { variant: 'warn', text: `作废结果未知：暂时读不到${options.noun}的状态，请重试或稍后重新打开本页核实。` }
    return { variant: 'warn', text: `作废结果未知：${options.noun}仍是生效中。重新核实只查询状态，不会再提交作废。` }
  })

  /** 提示旁放「重新核实」按钮的时机：结果未知、详情读得到、仍生效中；已作废（核实完成）、读不到状态（错误态自带重试）与被拒时都不放。 */
  const canReread = computed(() =>
    voidUncertain.value && !voidNotice.value && !options.isError.value && options.view.value !== undefined && options.view.value.status !== 'void')

  /** 结果未知只读核实：记下待核实标志后重读详情，不重发作废请求；之后提示随当前详情状态计算。 */
  async function verifyByReread(): Promise<void> {
    voidNotice.value = null
    voidUncertain.value = true
    await options.refetch()
  }

  /** 确认作废：在途时不重复发起；成功由页面写缓存后提示；409 显示 Service 原句；结果未知按编号重读详情核实。 */
  async function submitVoid(): Promise<void> {
    if (voidInFlight.value) return
    voidInFlight.value = true
    voidNotice.value = null
    voidUncertain.value = false
    try {
      const outcome = await options.submit()
      if (options.applySuccess(outcome)) voidNotice.value = { variant: 'ok', text: '已作废。' }
      else await verifyByReread()
    } catch (submitError) {
      if (isUnknownOutcome(submitError)) await verifyByReread()
      else voidNotice.value = { variant: 'err', text: withPeriod(`作废没有完成：${loadFailureMessage(submitError)}`) }
    } finally {
      voidInFlight.value = false
    }
  }

  return { voidInFlight, voidOutcomeNotice, canReread, submitVoid, verifyByReread }
}
