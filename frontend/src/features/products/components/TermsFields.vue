<template>
  <FormField id="product-name" label="产品名称" required :hint="hintFor(`产品名称 1～100 个字符，例如「${NAME_EXAMPLES[shape]}」。`)" :error="errors.name">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        :value="name"
        class="input"
        type="text"
        name="name"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="emit('update:name', ($event.target as HTMLInputElement).value)"
      />
    </template>
  </FormField>
  <FormField id="product-price" label="价格（元）" required :hint="hintFor('0.01～99999999.99，最多两位小数，例如 399.00。')" :error="errors.price">
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        :value="price"
        class="input"
        type="text"
        name="price"
        inputmode="decimal"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="emit('update:price', ($event.target as HTMLInputElement).value)"
      />
    </template>
  </FormField>

  <FormField
    v-if="shape === 'duration'"
    id="product-valid-days" label="有效天数" required
    :hint="hintFor('1 以上的整数。')" :error="errors.validDays"
  >
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        :value="validDays"
        class="input"
        type="text"
        name="validDays"
        inputmode="numeric"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="emit('update:validDays', ($event.target as HTMLInputElement).value)"
      />
    </template>
  </FormField>
  <FormField
    v-if="shape === 'duration'"
    id="product-start-policy" label="生效策略" required
    :hint="hintFor('立即生效：从付款当天开始计算；并入当前有效期：接在会员现有期限卡之后。')"
  >
    <template #default="{ id, required, describedby }">
      <select
        :id="id"
        class="select"
        name="startPolicy"
        :value="startPolicy"
        :disabled="frozen"
        :aria-required="required"
        :aria-describedby="describedby"
        @change="emit('update:startPolicy', ($event.target as HTMLSelectElement).value as StartPolicy)"
      >
        <option value="immediate">立即生效</option>
        <option value="append">并入当前有效期</option>
      </select>
    </template>
  </FormField>

  <FormField
    v-if="shape === 'visit'"
    id="product-total-entries" label="入场次数" required
    :hint="hintFor('1 以上的整数，例如 30。')" :error="errors.totalEntries"
  >
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        :value="totalEntries"
        class="input"
        type="text"
        name="totalEntries"
        inputmode="numeric"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="emit('update:totalEntries', ($event.target as HTMLInputElement).value)"
      />
    </template>
  </FormField>

  <FormField
    v-if="shape === 'lesson-package'"
    id="product-lesson-credits" label="课节数" required
    :hint="hintFor('1 以上的整数，例如 10。')" :error="errors.lessonCredits"
  >
    <template #default="{ id, invalid, required, describedby }">
      <input
        :id="id"
        :value="lessonCredits"
        class="input"
        type="text"
        name="lessonCredits"
        inputmode="numeric"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-required="required"
        :aria-describedby="describedby"
        @input="emit('update:lessonCredits', ($event.target as HTMLInputElement).value)"
      />
    </template>
  </FormField>
  <FormField
    v-if="shape === 'lesson-package'"
    id="product-package-valid-days" label="有效天数" :hint="hintFor('留空表示长期有效。')" :error="errors.validDays"
  >
    <template #default="{ id, invalid, describedby }">
      <input
        :id="id"
        :value="validDays"
        class="input"
        type="text"
        name="validDays"
        inputmode="numeric"
        autocomplete="off"
        :readonly="frozen"
        :aria-invalid="invalid"
        :aria-describedby="describedby"
        @input="emit('update:validDays', ($event.target as HTMLInputElement).value)"
      />
    </template>
  </FormField>
</template>
<script setup lang="ts">
import FormField from '../../../shared/components/FormField.vue'
import type { StartPolicy } from '../api'
import type { ProductFormErrors } from '../validation'

/** 条款形状：期限卡 / 次卡 / 私教课包，各渲染自己的字段组。 */
type Shape = 'duration' | 'visit' | 'lesson-package'

/** 名称帮助的示例随条款形状取值：期限卡、次卡与私教课包各给一个同形状的名称。 */
const NAME_EXAMPLES: Record<Shape, string> = {
  duration: '30 天期限卡',
  visit: '30 次入场卡',
  'lesson-package': '10 节私教课包',
}

const props = defineProps<{
  shape: Shape
  name: string
  price: string
  validDays: string
  startPolicy: StartPolicy
  totalEntries: string
  lessonCredits: string
  errors: ProductFormErrors
  /** 待核实面板期间输入冻结为提交值，只读。 */
  frozen: boolean
}>()

const emit = defineEmits<{
  'update:name': [value: string]
  'update:price': [value: string]
  'update:validDays': [value: string]
  'update:startPolicy': [value: StartPolicy]
  'update:totalEntries': [value: string]
  'update:lessonCredits': [value: string]
}>()

/** 冻结时所有字段的帮助文字换成同一句冻结说明。 */
function hintFor(normal: string): string {
  return props.frozen ? '核实期间这些字段不能修改。' : normal
}
</script>
