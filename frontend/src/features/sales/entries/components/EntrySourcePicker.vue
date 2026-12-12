<template>
  <fieldset class="entry-source" aria-label="选择入场来源">
    <legend class="entry-source__legend">选择入场来源</legend>
    <div v-for="group in groups" :key="group.label" class="entry-source__group">
      <p class="entry-source__label">{{ group.label }}</p>
      <label v-for="option in group.options" :key="option.key" class="entry-source__option">
        <input
          type="radio"
          name="entry-source"
          class="entry-source__radio"
          :value="option.key"
          :checked="modelValue === option.key"
          :disabled="disabled"
          @change="emit('update:modelValue', option.key)"
        />
        <span class="entry-source__name">{{ option.name }}</span>
        <span class="entry-source__detail">{{ option.detail }}</span>
        <span v-if="option.note" class="entry-source__note">{{ option.note }}</span>
      </label>
    </div>
  </fieldset>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import type { EntrySourceKind } from '../api'
import type { EntityId } from '../../../../shared/api/types'

/** 候选来源的单选选项：`key` 是提交前还原来源的凭据（`kind:id`）。 */
export interface EntrySourceOption {
  key: string
  kind: EntrySourceKind
  id: EntityId
  name: string
  detail: string
  note?: string
}

const props = defineProps<{
  options: EntrySourceOption[]
  modelValue: string
  disabled?: boolean
}>()

const emit = defineEmits<{ 'update:modelValue': [key: string] }>()

/** 按来源种类分组显示；一组没有候选时整组不出现。 */
const groups = computed(() => {
  const byKind = new Map<string, EntrySourceOption[]>()
  for (const option of props.options) {
    const bucket = byKind.get(option.kind) ?? []
    bucket.push(option)
    byKind.set(option.kind, bucket)
  }
  const order: ReadonlyArray<[EntrySourceKind, string]> = [
    ['duration_gym_card', '期限卡'],
    ['visit_gym_card', '次卡'],
    ['booking', '当日预约'],
  ]
  return order
    .filter(([kind]) => (byKind.get(kind) ?? []).length > 0)
    .map(([kind, label]) => ({ label, options: byKind.get(kind) ?? [] }))
})
</script>
