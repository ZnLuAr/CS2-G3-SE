<template>
  <div class="sheet sale-pending" aria-label="销售结果待核实">
    <NoticeBar variant="warn" title="销售结果待核实">
      <p>上次提交没有收到明确结果，销售可能已经办理。查询或重试都使用同一个编号，不会重复收款、重复发权益。</p>
      <p v-if="note === 'notFound'">刚刚查询过，还没有查到这次提交的结果。可以稍后再查，或按原内容重试。</p>
      <p v-else-if="note === 'failed'">暂时无法查询，请稍后再查。</p>
    </NoticeBar>

    <dl class="kv sale-summary">
      <dt>会员编号</dt>
      <dd class="num">{{ record.input.memberId }}</dd>
      <template v-if="isGymCardSaleInput(record.input)">
        <dt>产品</dt>
        <dd>健身房卡 <span class="num">{{ record.input.gymCardProductId }}</span></dd>
      </template>
      <template v-else>
        <dt>产品</dt>
        <dd>私教课包 <span class="num">{{ record.input.lessonPackageProductId }}</span></dd>
      </template>
      <dt>付款方式</dt>
      <dd>{{ METHOD_LABELS[record.input.method] }}</dd>
      <dt>请求编号</dt>
      <dd class="num">{{ record.requestId }}</dd>
    </dl>

    <div class="form__actions">
      <button type="button" class="btn btn-primary" :disabled="verifying || retrying" @click="emit('verify')">
        {{ verifying ? '正在查询…' : '查询销售结果' }}
      </button>
      <button type="button" class="btn btn-secondary" :disabled="verifying || retrying" @click="emit('retry')">
        {{ retrying ? '正在销售…' : '按原内容重试' }}
      </button>
      <button type="button" class="btn btn-quiet" :disabled="verifying || retrying" @click="emit('dismiss')">
        不再等待
      </button>
    </div>
    <p class="footnote">「按原内容重试」会以同一编号与同一内容重发提交；服务端已受理时会返回原结果，不会产生第二笔销售。</p>
  </div>
</template>
<script setup lang="ts">
import NoticeBar from '../../../shared/components/NoticeBar.vue'
import type { PendingCommand } from '../../../shared/pendingCommands'
import { METHOD_LABELS } from '../types'
import type { GymCardSaleInput, LessonPackageSaleInput } from '../types'
import { isGymCardSaleInput } from '../validation'

/**
 * 销售办理页的待核实面板：上次提交结果未知（或刷新后恢复了记录）时替代表单区。
 * 只提供按编号查询、用户明确点击的按原内容重试与放弃等待；页面加载时的自动核实只发查询。
 */
defineProps<{
  record: PendingCommand<GymCardSaleInput | LessonPackageSaleInput>
  /** unchecked 还没有查询结果；notFound 查到「未建立」；failed 查询本身失败。 */
  note: 'unchecked' | 'notFound' | 'failed'
  /** 正在按编号查询。 */
  verifying: boolean
  /** 正在按原内容重发提交。 */
  retrying: boolean
}>()

const emit = defineEmits<{ verify: []; retry: []; dismiss: [] }>()
</script>
