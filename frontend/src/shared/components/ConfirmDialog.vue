<template>
  <dialog ref="dialogEl" class="dialog" :aria-labelledby="titleId" @close="emit('update:open', false)" @click="onBackdrop">
    <div class="dialog__body">
      <h2 :id="titleId" class="dialog__title">{{ title }}</h2>
      <p class="dialog__message">{{ message }}</p>
      <div class="dialog__actions">
        <button type="button" class="btn btn-primary" @click="close()">{{ cancelLabel }}</button>
        <button type="button" class="btn" :class="danger ? 'btn-danger btn-danger--solid' : 'btn-secondary'" @click="confirm()">{{ confirmLabel }}</button>
      </div>
    </div>
  </dialog>
</template>
<script setup lang="ts">
import { onMounted, ref, useId, watch } from 'vue'

/**
 * 确认对话框，用原生 <dialog> 的模态模式（焦点留在对话框内，Esc 关闭）。
 * open 为 true 时打开；关闭（Esc、点遮罩、按钮）后发出 update:open(false)，确认按钮另外发出 confirm。
 * 取消是主按钮，确认按钮在 danger 时为实色红（页面上只用红字次按钮，实色红留给这里的二次确认），避免误点破坏性操作。
 */
const props = withDefaults(defineProps<{
  open: boolean
  title: string
  message: string
  confirmLabel: string
  cancelLabel?: string
  danger?: boolean
}>(), { cancelLabel: '取消', danger: false })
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
  close()
}

// 模态对话框自带 padding 为 0、内容在 .dialog__body 里，所以点到 <dialog> 本身只会发生在遮罩上。
function onBackdrop(event: MouseEvent): void {
  if (event.target === dialogEl.value) close()
}
</script>
