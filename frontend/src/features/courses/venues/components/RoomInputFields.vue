<template>
  <FormField :id="nameId" label="名称" required :hint="readonly ? undefined : NAME_HINT" :error="errors?.name">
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
  <FormField :id="locationId" label="位置" :hint="readonly ? undefined : LOCATION_HINT" :error="errors?.location">
    <template #default="{ id, invalid, describedby }">
      <input
        :id="id"
        :value="modelValue.location"
        class="input"
        type="text"
        name="location"
        autocomplete="off"
        :readonly="readonly"
        :aria-invalid="invalid"
        :aria-describedby="describedby"
        @input="patch({ location: ($event.target as HTMLInputElement).value })"
      />
    </template>
  </FormField>
</template>
<script setup lang="ts">
import { ref, useId } from 'vue'
import FormField from '../../../../shared/components/FormField.vue'
import type { RoomFormErrors } from '../validation'

const NAME_HINT = '最多 100 个字符。'
const LOCATION_HINT = '可留空，最多 200 个字符。'

/** 建档与修改共用的名称、位置两个字段；输入的 id 用 useId 生成，两个面板同时只挂一个也不会重号。 */
const props = withDefaults(defineProps<{
  modelValue: { name: string; location: string }
  errors?: RoomFormErrors
  readonly?: boolean
}>(), { errors: undefined, readonly: false })
const emit = defineEmits<{ 'update:modelValue': [value: { name: string; location: string }] }>()

const nameId = useId()
const locationId = useId()

function patch(part: Partial<{ name: string; location: string }>): void {
  emit('update:modelValue', { ...props.modelValue, ...part })
}

/** 进入编辑态时面板把焦点移到名称输入：切换按钮随查看态一起消失，不移焦点的话焦点会掉到页面顶部。 */
const nameInput = ref<HTMLInputElement | null>(null)
function focusName(): void {
  nameInput.value?.focus()
}
defineExpose({ focusName })
</script>
