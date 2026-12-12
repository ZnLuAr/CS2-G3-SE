<template>
  <div class="gift-terms">
    <ProductPicker
      v-if="showTrigger"
      id="gift-trigger"
      v-model="triggerValue"
      label="触发课包产品"
      variant="trigger"
      hint="购买这个课包时附赠奖励卡；停售的课包不能带出启用的规则版本。"
      :frozen="frozen"
      :error="errors.triggerProductId"
    />
    <div v-else class="field">
      <span class="field__label">触发课包产品</span>
      <p class="gift-readonly">{{ triggerLabel }}</p>
      <span class="field__hint">替换沿原规则的触发课包产品，不能改选。</span>
    </div>

    <ProductPicker
      id="gift-reward"
      v-model="rewardValue"
      label="奖励期限卡产品"
      variant="reward"
      hint="购买触发课包时附赠这张卡；只有启用赠送资格的期限卡可选。"
      :frozen="frozen"
      :error="errors.rewardGymCardProductId"
    />

    <div class="gift-terms__pair">
      <FormField id="gift-quantity" label="奖励数量" required :hint="quantityHint" :error="errors.rewardQuantity">
        <template #default="{ id, invalid, describedby }">
          <input
            :id="id"
            class="input num"
            type="text"
            inputmode="numeric"
            autocomplete="off"
            :value="rewardQuantity"
            :aria-invalid="invalid"
            :aria-describedby="describedby"
            :disabled="policyFixed"
            maxlength="10"
            @input="onQuantityInput"
          >
        </template>
      </FormField>
      <FormField id="gift-policy" label="激活策略" required hint="赠卡有效期的起算方式。">
        <template #default="{ describedby }">
          <div class="gift-policy" role="radiogroup" aria-label="激活策略" :aria-describedby="describedby">
            <label class="gift-policy__option">
              <input
                type="radio"
                name="gift-policy"
                value="immediate"
                :checked="activationPolicy === 'immediate'"
                :disabled="frozen"
                @change="emit('update:activationPolicy', 'immediate')"
              >
              <span>立即生效</span>
              <span class="gift-policy__note">从购买当天起算</span>
            </label>
            <label class="gift-policy__option">
              <input
                type="radio"
                name="gift-policy"
                value="append"
                :checked="activationPolicy === 'append'"
                :disabled="frozen"
                @change="emit('update:activationPolicy', 'append')"
              >
              <span>顺序接续</span>
              <span class="gift-policy__note">接在会员现有期限卡之后</span>
            </label>
          </div>
        </template>
      </FormField>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, watch } from 'vue'
import FormField from '../../../../shared/components/FormField.vue'
import type { EntityId } from '../../../../shared/api/types'
import type { GiftActivationPolicy } from '../api'
import type { GiftRuleFormErrors } from '../validation'
import ProductPicker from './ProductPicker.vue'

/**
 * 赠卡条款的字段组：触发课包选择（新建页显示，替换页只读展示）、奖励期限卡选择、
 * 奖励数量与激活策略。策略切到「立即生效」时数量自动固定为 1（合同：该策略数量恒为 1）。
 */
const props = defineProps<{
  /** true 显示触发选择器；false 显示只读的触发产品（替换沿原规则）。 */
  showTrigger: boolean
  /** 触发产品的编号；showTrigger 为 false 时（替换页）不传。 */
  triggerProductId?: EntityId | null
  /** 只读触发产品的显示文本（「名称（编号）」），showTrigger 为 false 时使用。 */
  triggerLabel: string
  rewardGymCardProductId: EntityId | null
  rewardQuantity: string
  activationPolicy: GiftActivationPolicy
  errors: GiftRuleFormErrors
  frozen?: boolean
}>()
const emit = defineEmits<{
  'update:triggerProductId': [productId: EntityId]
  'update:rewardGymCardProductId': [productId: EntityId]
  'update:rewardQuantity': [quantity: string]
  'update:activationPolicy': [policy: GiftActivationPolicy]
}>()

/** 立即生效策略下数量固定为 1：输入框禁用，由本组件回写。 */
const policyFixed = computed(() => props.activationPolicy === 'immediate')
const quantityHint = computed(() => (policyFixed.value ? '立即生效时固定为 1。' : '一次附赠的期限卡张数。'))

watch(() => props.activationPolicy, policy => {
  if (policy === 'immediate' && props.rewardQuantity !== '1') emit('update:rewardQuantity', '1')
})

const triggerValue = computed({
  get: () => props.triggerProductId ?? null,
  set: value => { if (value !== null) emit('update:triggerProductId', value) },
})
const rewardValue = computed({
  get: () => props.rewardGymCardProductId,
  set: value => { if (value !== null) emit('update:rewardGymCardProductId', value) },
})

function onQuantityInput(event: Event): void {
  emit('update:rewardQuantity', (event.target as HTMLInputElement).value)
}
</script>
