<template>
  <div class="product-type-seg">
    <div class="seg" role="group" aria-label="产品类别">
      <button
        v-for="option in TYPE_OPTIONS" :key="option.value" type="button"
        :disabled="frozen" :aria-pressed="modelValue === option.value" @click="selectType(option.value)"
      >{{ option.label }}</button>
    </div>
    <div v-if="gymCardKind !== undefined" class="seg" role="group" aria-label="健身卡种类">
      <button
        v-for="option in KIND_OPTIONS" :key="option.value" type="button"
        :disabled="frozen" :aria-pressed="gymCardKind === option.value" @click="selectKind(option.value)"
      >{{ option.label }}</button>
    </div>
  </div>
</template>
<script setup lang="ts">
import type { ProductType } from '../api'

const TYPE_OPTIONS: ReadonlyArray<{ value: ProductType; label: string }> = [
  { value: 'gym-card', label: '健身房卡' }, { value: 'lesson-package', label: '私教课包' },
]
const KIND_OPTIONS: ReadonlyArray<{ value: 'duration' | 'visit'; label: string }> = [
  { value: 'duration', label: '期限卡' }, { value: 'visit', label: '次卡' },
]

/**
 * 产品类别分段；建档页另传 gymCardKind 渲染健身卡内的「期限卡 / 次卡」第二级分段，
 * 列表页不传（列表页的种类由表格里的徽标说明）。frozen 为真时分段按钮禁用：
 * 提交中或停在结果面板期间，种类切换会清空种类专属字段，不能进行。
 */
defineProps<{ modelValue: ProductType; gymCardKind?: 'duration' | 'visit'; frozen?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: ProductType]; 'update:gymCardKind': [value: 'duration' | 'visit'] }>()

function selectType(value: ProductType): void {
  if (value !== 'gym-card' && value !== 'lesson-package') return
  emit('update:modelValue', value)
}

function selectKind(value: 'duration' | 'visit'): void {
  emit('update:gymCardKind', value)
}
</script>
