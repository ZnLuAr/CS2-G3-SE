<template>
  <div class="field">
    <label class="field__label" :for="`${id}-keyword`">{{ label }}<span class="field__req" aria-hidden="true">*</span></label>
    <span v-if="hint" :id="`${id}-hint`" class="field__hint">{{ hint }}</span>

    <div class="gift-picker">
      <label class="search gift-picker__search">
        <svg width="18" height="18" viewBox="0 0 18 18" aria-hidden="true"><circle cx="8" cy="8" r="5.25" fill="none" stroke="currentColor" stroke-width="1.5" /><path d="M12 12l3.5 3.5" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" /></svg>
        <input
          :id="`${id}-keyword`"
          v-model="keyword"
          class="input"
          type="search"
          placeholder="按名称搜索"
          aria-label="产品名称关键字"
          :maxlength="KEYWORD_MAX_LENGTH"
          :disabled="frozen"
        >
      </label>

      <p v-if="error" :id="`${id}-error`" class="field__error" role="alert">
        <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="7" fill="none" stroke="currentColor" stroke-width="2" /><path d="M8 4.5v5M8 11.5v.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" /></svg>
        {{ error }}
      </p>
      <p v-else-if="directoryFailed" class="gift-picker__note">产品列表暂时无法读取，不能选择{{ variant === 'trigger' ? '课包' : '期限卡' }}；其他筛选功能不受影响，可稍后重试。</p>
      <template v-else>
        <p v-if="selected" class="gift-picker__picked" data-testid="gift-picker-selected">
          已选择：<strong>{{ selected.name }}</strong>（编号 <span class="num">{{ selected.id }}</span>，{{ selected.price }} 元）
        </p>
        <p v-else class="gift-picker__note">从下面选择一项；支持先按名称搜索。</p>
        <div class="gift-picker__list" role="radiogroup" :aria-label="label">
          <p v-if="rows.length === 0" class="gift-picker__note">没有符合条件的产品。</p>
          <label
            v-for="row in rows"
            :key="row.entry.id"
            class="gift-picker__row"
            :class="{ 'gift-picker__row--selected': row.entry.id === modelValue, 'gift-picker__row--disabled': row.disabled }"
          >
            <input
              type="radio"
              :name="`${id}-options`"
              :value="row.entry.id"
              :checked="row.entry.id === modelValue"
              :disabled="row.disabled || frozen"
              @change="pick(row.entry.id)"
            >
            <span class="gift-picker__name">{{ row.entry.name }}</span>
            <span class="num gift-picker__id">{{ row.entry.id }}</span>
            <span class="gift-picker__terms">{{ productTermsText(row.entry) }}</span>
            <span class="gift-picker__badges">
              <span v-if="row.disabled" class="badge badge-off">{{ row.disabledReason }}</span>
              <span v-else-if="!row.entry.isSaleEnabled" class="badge badge-off">已停售</span>
            </span>
          </label>
        </div>
      </template>
    </div>
  </div>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue'
import type { EntityId } from '../../../../shared/api/types'
import { productTermsText, type GymCardProductView, type LessonPackageProductView } from '../../api'
import { KEYWORD_MAX_LENGTH } from '../../listQuery'
import { useProductDirectory } from '../api'

/**
 * 产品候选选择器：搜索框在产品目录上即时过滤，结果列表单选。触发侧列课包（停售禁选：
 * 停售课包不能带出启用的规则版本），奖励侧列期限卡（未启用赠送资格的禁选；次卡不会出现在列表里）。
 * 目录读取失败时不能选择，但不影响页面其他部分。
 */
const props = defineProps<{
  /** 字段 id 前缀：搜索输入、单选组与错误提示的关联标识都由它拼出。 */
  id: string
  label: string
  /** trigger 是触发课包，reward 是奖励期限卡。 */
  variant: 'trigger' | 'reward'
  modelValue: EntityId | null
  frozen?: boolean
  error?: string
  hint?: string
}>()
const emit = defineEmits<{ 'update:modelValue': [productId: EntityId] }>()

/** 搜索关键字是组件内部草稿，输入即过滤目录，不向页面暴露。 */
const keyword = ref('')

const { products, failed: directoryFailed } = useProductDirectory()

interface PickerRow {
  entry: GymCardProductView | LessonPackageProductView
  disabled: boolean
  disabledReason: string
}

/** 目录过滤：先按变体取对应类别的产品，再按关键字包含匹配名称。 */
const rows = computed<PickerRow[]>(() => {
  const needle = keyword.value.trim()
  const result: PickerRow[] = []
  for (const entry of products.value.values()) {
    const isPackage = !('kind' in entry)
    if (props.variant === 'trigger' ? !isPackage : isPackage || entry.kind !== 'duration') continue
    if (needle && !entry.name.includes(needle)) continue
    if (props.variant === 'trigger') {
      result.push({ entry, disabled: !entry.isSaleEnabled, disabledReason: '已停售' })
    } else {
      result.push({ entry, disabled: !entry.isGiftEnabled, disabledReason: '已停赠' })
    }
  }
  return result
})

/** 当前选中的产品视图：面板顶部的已选择摘要用它显示，编号不在目录里时为 null。 */
const selected = computed(() => (props.modelValue === null ? null : products.value.get(props.modelValue) ?? null))

function pick(productId: EntityId): void {
  emit('update:modelValue', productId)
}
</script>
