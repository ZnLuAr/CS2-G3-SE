<template>
  <div class="gift-actions">
    <span class="product-action__label" id="gift-active-label">启用状态</span>
    <p class="product-action__state">
      <span class="badge" :class="view.isActive ? 'badge-ok' : 'badge-off'">{{ view.isActive ? '启用中' : '已停用' }}</span>
    </p>
    <button
      type="button" class="btn" :class="view.isActive ? 'btn-danger' : 'btn-secondary'"
      :disabled="busy" @click="open()"
    >{{ view.isActive ? '停用' : '启用' }}</button>

    <ConfirmDialog
      v-if="confirming"
      v-model:open="confirming"
      :title="view.isActive ? '停用这个版本的赠卡规则？' : '启用这个版本的赠卡规则？'"
      :message="confirmMessage"
      :confirm-label="view.isActive ? '停用' : '启用'"
      cancel-label="取消"
      :danger="view.isActive"
      @confirm="confirm()"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import { giftPolicyLabel, type GiftRuleView } from '../api'

/**
 * 详情页的启用开关：停用是 danger、启用是次按钮，动作先经确认对话框，确认后才向页面发事件。
 * 启用的后果（同一课包同时只能有一个启用版本）写在确认正文里。
 */
const props = defineProps<{
  view: GiftRuleView
  /** 启停请求在途或待核实时停用按钮，避免并发变更同一状态。 */
  busy: boolean
}>()
const emit = defineEmits<{ 'set-active': [active: boolean] }>()

const confirming = ref(false)
const confirmMessage = computed(() => (props.view.isActive
  ? '停用后购买触发课包不再附赠这张卡；已发放的赠卡不受影响。'
  : `启用后购买触发课包会附赠 ${props.view.rewardQuantity} 张奖励卡（${giftPolicyLabel(props.view.activationPolicy)}）；同一课包同时只有一个启用的版本。`))

function open(): void {
  confirming.value = true
}

function confirm(): void {
  emit('set-active', !props.view.isActive)
}
</script>
