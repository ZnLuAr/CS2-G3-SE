<template>
  <!-- rows-plain 限定窄屏展开行的布局规则作用在本页表格；行内没有可点击的动作，不参与共享的手形光标规则 -->
  <table class="data rows-plain">
    <thead>
      <tr>
        <th class="c-id" scope="col">记录编号</th>
        <th v-if="showMember" class="c-member" scope="col">会员编号</th>
        <th class="c-time" scope="col">测量时间</th>
        <th class="c-height" scope="col">身高 (cm)</th>
        <th class="c-weight" scope="col">体重 (kg)</th>
        <th class="c-fat" scope="col">体脂率 (%)</th>
        <th class="c-action" scope="col"><span class="sr-only">操作</span></th>
      </tr>
    </thead>
    <tbody>
      <template v-for="record in rows" :key="record.id">
        <tr :class="{ 'is-expanded': expandedId === record.id }">
          <td class="c-id num">{{ record.id }}</td>
          <td v-if="showMember" class="c-member num">{{ record.memberId }}</td>
          <td class="c-time num">{{ formatDateTime(record.measuredAt) }}</td>
          <td class="c-height num">{{ record.heightCm }}</td>
          <td class="c-weight num">{{ record.weightKg }}</td>
          <td class="c-fat num" :class="record.bodyFatPct === null ? 'empty-cell' : ''">{{ record.bodyFatPct ?? '—' }}</td>
          <td class="c-action">
            <button type="button" class="btn btn-secondary btn-expand" :aria-expanded="expandedId === record.id" @click="toggle(record.id)">
              {{ expandedId === record.id ? '收起' : '详情' }}
            </button>
          </td>
        </tr>
        <!-- 行内展开详情：同一时刻只展开一行，展开另一行时收起前一行 -->
        <tr v-if="expandedId === record.id" class="expanded-row">
          <td :colspan="showMember ? 7 : 6">
            <div class="sheet expanded-sheet">
              <MeasurementDetail :record="record" :show-member="showMember" />
            </div>
          </td>
        </tr>
      </template>
    </tbody>
  </table>
</template>
<script setup lang="ts">
/**
 * 体测历史列表：行内展开单条详情（不做子路由），体脂未测显示破折号。
 * 会员页不显示会员编号列（恒为本人），教练页显示；是否显示由 showMember 控制。
 */
import { ref } from 'vue'
import { formatDateTime } from '../../../shared/format'
import type { MeasurementView } from '../api'
import MeasurementDetail from './MeasurementDetail.vue'

defineProps<{ rows: MeasurementView[]; showMember?: boolean }>()

const expandedId = ref<string | null>(null)

function toggle(recordId: string): void {
  expandedId.value = expandedId.value === recordId ? null : recordId
}
</script>
