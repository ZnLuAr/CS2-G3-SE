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
  <div class="field">
    <span class="field__label">类型</span>
    <span class="field__hint">当前只支持私教课程。</span>
    <p class="course-kind">私教</p>
  </div>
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
 * 名称、说明、默认时长三个输入加只读的类型文字；新建面板与详情面板的编辑态共用。
 * values 是表单里的原始字符串，校验与规范化在调用方（normalizeCourseInput）。
 */
const props = defineProps<{ values: CourseFormValues; errors: CourseFormErrors; readonly?: boolean }>()
const emit = defineEmits<{ 'update:values': [values: CourseFormValues] }>()

const nameId = useId()
const descriptionId = useId()
const durationId = useId()

function onInput(field: keyof CourseFormValues, event: Event): void {
  emit('update:values', { ...props.values, [field]: (event.target as HTMLInputElement).value })
}
</script>
