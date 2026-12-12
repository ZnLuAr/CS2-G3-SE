<template>
  <dialog ref="dialogEl" class="dialog" :aria-labelledby="titleId" @cancel="onCancelRequest" @close="emit('update:open', false)" @click="onBackdrop">
    <div class="dialog__body">
      <h2 :id="titleId" class="dialog__title">{{ title }}</h2>
      <p v-for="(line, index) in lines" :key="index" class="dialog__message">{{ line }}</p>
      <NoticeBar v-if="error" variant="err">{{ error }}</NoticeBar>
      <div class="dialog__actions">
        <button type="button" class="btn btn-primary" :disabled="pending" @click="close()">{{ cancelLabel }}</button>
        <button type="button" class="btn btn-secondary" :disabled="pending" @click="confirm()">
          {{ pending ? pendingLabel : confirmLabel }}
        </button>
      </div>
    </div>
  </dialog>
</template>
<script setup lang="ts">
import { onMounted, ref, useId, watch } from 'vue'
import NoticeBar from '../../../shared/components/NoticeBar.vue'

/**
 * 取消预约的确认对话框，我的预约与前台办理共用（正文行与按钮文字由调用方按角色给出）。
 * 用原生 <dialog> 的模态模式；提交在途时按钮都禁用，Esc 与遮罩点击也不关闭（迟到拒绝的说明显示在对话框里）；
 * 服务端拒绝的说明显示在正文下方，输入无内容可保留。
 * 取消是主按钮，避免误点破坏性操作。
 */
const props = withDefaults(defineProps<{
  open: boolean
  title: string
  /** 正文的说明行，按顺序显示（课次、时间、取消影响）。 */
  lines: readonly string[]
  pending?: boolean
  /** 提交在途时确认按钮上的文字。 */
  pendingLabel?: string
  confirmLabel?: string
  cancelLabel?: string
  /** 服务端拒绝（409 等）的说明，显示在正文下方。 */
  error?: string | null
}>(), {
  pending: false,
  pendingLabel: '正在取消…',
  confirmLabel: '取消预约',
  cancelLabel: '再想想',
  error: null,
})
const emit = defineEmits<{ 'update:open': [open: boolean]; confirm: [] }>()

const dialogEl = ref<HTMLDialogElement | null>(null)
const titleId = useId()

onMounted(() => { if (props.open) dialogEl.value?.showModal() })
watch(() => props.open, open => { if (open) dialogEl.value?.showModal(); else dialogEl.value?.close() })

function close(): void {
  dialogEl.value?.close()
}

function confirm(): void {
  emit('confirm')
}

// 提交在途时拦下 Esc 触发的关闭：取消 cancel 事件后浏览器不再关对话框，迟到拒绝的说明仍有处显示。
function onCancelRequest(event: Event): void {
  if (props.pending) event.preventDefault()
}

// 模态对话框自带 padding 为 0、内容在 .dialog__body 里，所以点到 <dialog> 本身只会发生在遮罩上。
function onBackdrop(event: MouseEvent): void {
  if (props.pending || event.target !== dialogEl.value) return
  close()
}
</script>
