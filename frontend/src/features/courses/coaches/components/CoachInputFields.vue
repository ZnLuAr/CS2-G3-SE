<template>
  <FormField :id="nameId" label="姓名" required :hint="readonly ? undefined : NAME_HINT" :error="errors?.name">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        ref="nameInput"
        :value="modelValue.name"
        class="input"
        type="text"
        name="name"
        autocomplete="off"
        :readonly="readonly"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="patch({ name: ($event.target as HTMLInputElement).value })"
      />
    </template>
  </FormField>
  <FormField :id="phoneId" label="联系方式" :hint="readonly ? undefined : PHONE_HINT" :error="errors?.phone">
    <template #default="{ id, invalid, describedby }">
      <input
        :id="id"
        ref="phoneInput"
        :value="modelValue.phone"
        class="input"
        type="text"
        name="phone"
        autocomplete="off"
        :readonly="readonly"
        :aria-invalid="invalid"
        :aria-describedby="describedby"
        @input="patch({ phone: ($event.target as HTMLInputElement).value })"
      />
    </template>
  </FormField>
</template>
<script setup lang="ts">
import { ref, useId } from 'vue'
import FormField from '../../../../shared/components/FormField.vue'
import type { CoachFormErrors } from '../validation'

const NAME_HINT = '最多 100 个字符。'
// 联系方式的列表脱敏对非 11 位的值只显示星号，帮助文案不按「前 3 位和后 4 位」的口径写；句子控制在 390 宽一行内。
const PHONE_HINT = '可留空，最多 32 个字符，列表里脱敏显示。'

/** 建档与修改共用的姓名、联系方式两个字段；输入的 id 用 useId 生成，两个面板同时只挂一个也不会重号。 */
const props = withDefaults(defineProps<{
  modelValue: { name: string; phone: string }
  errors?: CoachFormErrors
  readonly?: boolean
}>(), { errors: undefined, readonly: false })
const emit = defineEmits<{ 'update:modelValue': [value: { name: string; phone: string }] }>()

const nameId = useId()
const phoneId = useId()

function patch(part: Partial<{ name: string; phone: string }>): void {
  emit('update:modelValue', { ...props.modelValue, ...part })
}

/** 进入编辑态时面板把焦点移到姓名输入：切换按钮随查看态一起消失，不移焦点的话焦点会掉到页面顶部。
    提交被拒后面板也用它把焦点移到第一个出错的字段。 */
const nameInput = ref<HTMLInputElement | null>(null)
const phoneInput = ref<HTMLInputElement | null>(null)
function focusField(field: 'name' | 'phone'): void {
  ;(field === 'name' ? nameInput.value : phoneInput.value)?.focus()
}
defineExpose({ focusName: () => focusField('name'), focusField })
</script>
