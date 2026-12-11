<template>
  <table class="data waitlist-table">
    <thead>
      <tr>
        <th v-if="mode === 'front'" class="c-member" scope="col">会员编号</th>
        <th class="c-session" scope="col">课次</th>
        <th class="c-joined" scope="col">加入时刻</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-position" scope="col">位置</th>
        <th class="c-action" scope="col">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.id">
        <td v-if="mode === 'front'" class="c-member num" data-label="会员编号">{{ row.memberId }}</td>
        <td class="c-session">
          <RouterLink v-if="mode === 'member'" class="name" :to="sessionDetailPath(row.sessionId)">课次 {{ row.sessionId }}</RouterLink>
          <template v-else>课次 {{ row.sessionId }}</template>
        </td>
        <td class="c-joined num" data-label="加入时刻">{{ formatDateTime(row.joinedAt) || '—' }}</td>
        <td class="c-status"><WaitlistStatusBadge :status="row.status" /></td>
        <td class="c-position" data-label="位置">
          <!-- 排队中显示当前位置；转正后位置由正式预约取代，退出与关闭没有位置 -->
          <span v-if="row.status === 'waiting' && row.queuePosition !== null" class="waitlist-position num">第 {{ row.queuePosition }} 位</span>
          <span v-else class="empty-cell">—</span>
        </td>
        <td class="c-action">
          <span class="booking-actions">
            <button
              v-if="row.status === 'waiting'"
              type="button"
              class="btn btn-secondary"
              @click="emit('leave', row)"
            >{{ mode === 'member' ? '退出候补' : '代退出' }}</button>
            <RouterLink v-else-if="row.status === 'promoted'" class="btn btn-secondary" :to="mode === 'member' ? '/bookings' : '/front/bookings'">
              {{ mode === 'member' ? '查看正式预约' : `查看预约 ${row.bookingId ?? ''}` }}
            </RouterLink>
            <span v-else class="empty-cell">—</span>
          </span>
        </td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink } from 'vue-router'
import type { WaitlistView } from '../api'
import { sessionDetailPath } from '../../../courses/sessions/listQuery'
import { formatDateTime } from '../../../../shared/format'
import WaitlistStatusBadge from './WaitlistStatusBadge.vue'

/**
 * 候补表格，会员的我的候补与前台候补办理共用；动作按钮的文字按 mode 区分（退出候补/代退出）。
 * 会员模式的课次编号链接到课次详情页，前台模式是纯文本（课次详情页只允许会员进入）；
 * 转正行的动作是查看正式预约的入口（取消预约在预约页处理，本页不重复实现）。
 */
defineProps<{ rows: WaitlistView[]; mode: 'member' | 'front' }>()
const emit = defineEmits<{ leave: [row: WaitlistView] }>()
</script>
