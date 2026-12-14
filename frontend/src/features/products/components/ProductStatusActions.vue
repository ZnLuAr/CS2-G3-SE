<template>
  <div class="product-actions">
    <div class="product-action">
      <span class="product-action__label" id="product-sale-label">销售状态</span>
      <p class="product-action__state">
        <span class="badge" :class="view.isSaleEnabled ? 'badge-ok' : 'badge-off'">{{ view.isSaleEnabled ? '销售中' : '已停售' }}</span>
      </p>
      <button
        type="button" class="btn" :class="view.isSaleEnabled ? 'btn-danger' : 'btn-secondary'"
        :disabled="busy" @click="open('sale')"
      >{{ view.isSaleEnabled ? '停售' : '恢复销售' }}</button>
    </div>
    <div v-if="isDuration" class="product-action">
      <span class="product-action__label" id="product-gift-label">赠送状态</span>
      <p class="product-action__state">
        <span class="badge" :class="duration.isGiftEnabled ? 'badge-ok' : 'badge-off'">{{ duration.isGiftEnabled ? '可赠送' : '已停赠送' }}</span>
      </p>
      <button
        type="button" class="btn" :class="duration.isGiftEnabled ? 'btn-danger' : 'btn-secondary'"
        :disabled="busy" @click="open('gift')"
      >{{ duration.isGiftEnabled ? '停用赠送' : '恢复赠送' }}</button>
    </div>

    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      :title="CONFIRM_COPY[current.action][current.enabled ? 'resume' : 'suspend'].title"
      :message="confirmMessage"
      :confirm-label="CONFIRM_COPY[current.action][current.enabled ? 'resume' : 'suspend'].confirm"
      cancel-label="取消"
      :danger="!current.enabled"
      @confirm="confirm()"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import ConfirmDialog from '../../../shared/components/ConfirmDialog.vue'
import type { DurationGymCardProductView, GymCardProductView, LessonPackageProductView } from '../api'

/** 详情页操作区：销售开关（三类产品都有）与赠送开关（仅期限卡）。动作先经确认对话框，确认后才向页面发事件。 */
const props = defineProps<{
  view: GymCardProductView | LessonPackageProductView
  /** 任一启停请求在途或待核实时停用按钮，避免并发变更同一状态。 */
  busy: boolean
}>()
const emit = defineEmits<{ 'sale-enabled': [enabled: boolean]; 'gift-enabled': [enabled: boolean] }>()

const duration = computed(() => props.view as DurationGymCardProductView)
const isDuration = computed(() => 'kind' in props.view && props.view.kind === 'duration')

/** 每个动作的确认文案（标题 / 确认按钮）；正文按产品名拼出，见 confirmMessage。 */
const CONFIRM_COPY = {
  sale: {
    suspend: { title: '停售这个产品？', confirm: '停售' },
    resume: { title: '恢复销售？', confirm: '恢复销售' },
  },
  gift: {
    suspend: { title: '停用赠送状态？', confirm: '停用赠送' },
    resume: { title: '恢复赠送状态？', confirm: '恢复赠送' },
  },
} as const

type Action = keyof typeof CONFIRM_COPY
type Target = { action: Action; enabled: boolean }

const confirming = ref(false)
const current = ref<Target>({ action: 'sale', enabled: true })

const confirmMessage = computed(() => {
  const name = props.view.name
  if (current.value.action === 'sale') {
    return current.value.enabled
      ? `恢复后「${name}」重新出现在可销售产品里。`
      : `停售后「${name}」不再出现在可销售产品里；已售出的卡和课包不受影响。`
  }
  return current.value.enabled
    ? `恢复后「${name}」可以再次作为赠卡发放。`
    : `停用后「${name}」不能再作为赠卡发放；如被启用中的赠卡规则引用，后端会拒绝这次变更。`
})

function open(action: Action): void {
  current.value = { action, enabled: action === 'sale' ? !props.view.isSaleEnabled : !(props.view as DurationGymCardProductView).isGiftEnabled }
  confirming.value = true
}

function confirm(): void {
  if (current.value.action === 'sale') emit('sale-enabled', current.value.enabled)
  else emit('gift-enabled', current.value.enabled)
}
</script>
