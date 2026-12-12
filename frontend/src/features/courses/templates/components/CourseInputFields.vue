<template>
  <FormField :id="nameId" label="课程名称" required hint="最多 100 个字符。" :error="errors.name">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        class="input"
        type="text"
        name="name"
        autocomplete="off"
        :value="values.name"
        :readonly="readonly"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="onInput('name', $event)"
      />
    </template>
  </FormField>
  <FormField :id="descriptionId" label="课程说明" hint="可留空，最多 1000 个字符。" :error="errors.description">
    <template #default="{ id, invalid, describedby }">
      <textarea
        :id="id"
        class="input input-area"
        name="description"
        rows="4"
        :value="values.description"
        :readonly="readonly"
        :aria-invalid="invalid"
        :aria-describedby="describedby"
        @input="onInput('description', $event)"
      ></textarea>
    </template>
  </FormField>
  <FormField :id="kindId" label="类型" hint="当前只支持私教课程。">
    <template #default="{ id, describedby }">
      <input
        :id="id"
        class="input"
        type="text"
        name="kind"
        autocomplete="off"
        value="私教"
        readonly
        :aria-describedby="describedby"
      />
    </template>
  </FormField>
  <FormField :id="durationId" label="默认时长" required hint="1 到 150 之间的整数，单位分钟。" :error="errors.durationMinutes">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        class="input"
        type="number"
        name="durationMinutes"
        inputmode="numeric"
        min="1"
        max="150"
        step="1"
        autocomplete="off"
        :value="values.durationMinutes"
        :readonly="readonly"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="onInput('durationMinutes', $event)"
      />
    </template>
  </FormField>
</template>
<script setup lang="ts">
import { useId } from 'vue'
import FormField from '../../../../shared/components/FormField.vue'
import type { CourseFormErrors, CourseFormValues } from '../validation'

/**
 * 名称、说明、默认时长三个输入加只读的类型输入框；新建面板与详情面板的编辑态共用。
 * values 是表单里的原始字符串，校验与规范化在调用方（normalizeCourseInput）。
 */
const props = defineProps<{ values: CourseFormValues; errors: CourseFormErrors; readonly?: boolean }>()
const emit = defineEmits<{ 'update:values': [values: CourseFormValues] }>()

const nameId = useId()
const descriptionId = useId()
// 类型不是可编辑字段，但保持与其他字段一致的「标签 → 帮助 → 控件」结构，标签用 label 关联到只读输入框。
const kindId = useId()
const durationId = useId()

function onInput(field: keyof CourseFormValues, event: Event): void {
  emit('update:values', { ...props.values, [field]: (event.target as HTMLInputElement).value })
}
</script>
