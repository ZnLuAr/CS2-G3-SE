<template>
  <div class="rating" role="radiogroup" aria-label="评分">
    <label v-for="value in 5" :key="value" class="rating__star" :class="value <= modelValue ? 'star--on' : 'star--off'">
      <input
        class="rating__input"
        type="radio"
        name="rating"
        :value="value"
        :checked="modelValue === value"
        :aria-label="`${value} 星`"
        @change="emit('update:modelValue', value)"
      />
      <span class="rating__glyph" aria-hidden="true">★</span>
    </label>
    <!-- 未选不显示值：0 星像已选好的评分，radio 的 aria-label 已提供可访问名称 -->
    <span v-if="modelValue > 0" class="rating__value num">{{ modelValue }} 星</span>
  </div>
</template>
<script setup lang="ts">
/**
 * 评分控件：原生 radio 组（radiogroup）加 CSS 星形，键盘 ←→↑↓ 与读屏语义由 radio 自带。
 * 五个触控目标各 44px；选中星用 --signal，未选星用 --line-control，颜色只用既有令牌。
 */
defineProps<{ modelValue: number }>()
const emit = defineEmits<{ 'update:modelValue': [value: number] }>()
</script>
