<template>
  <table class="data entitlement-table" :class="{ 'data--row-click': clickable }">
    <thead>
      <tr>
        <th class="c-name" scope="col">名称</th>
        <th class="c-kind" scope="col">种类</th>
        <th class="c-validity" scope="col">有效期 / 剩余次数</th>
        <th class="c-origin" scope="col">来源</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-actions" scope="col">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.id" :class="{ 'is-clickable': clickable }" @click="clickable && open(row.id)">
        <td class="c-name" data-label="名称">
          <RouterLink class="name" :to="gymCardDetailPath(row.id)" @click.stop>{{ row.name }}</RouterLink>
        </td>
        <td class="c-kind" data-label="种类">{{ row.kind === 'duration' ? '期限卡' : '次卡' }}</td>
        <!-- 期限卡显示日历窗口，次卡显示剩余次数；两者互斥，按判别键分派 -->
        <td v-if="row.kind === 'duration'" class="c-validity num" data-label="有效期">{{ row.validFrom }} ～ {{ row.validUntil }}</td>
        <td v-else class="c-validity num" data-label="剩余次数">{{ row.remainingEntries }}/{{ row.totalEntries }} 次</td>
        <td class="c-origin" data-label="来源">{{ row.origin.originKind === 'purchase' ? '购买' : '赠送' }}</td>
        <td class="c-status" data-label="状态"><EntitlementStatusBadge :status="row.status" /></td>
        <td class="c-actions" data-label="操作">
          <RouterLink class="btn btn-quiet" :to="gymCardDetailPath(row.id)" @click.stop>详情</RouterLink>
        </td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink, useRouter } from 'vue-router'
import type { GymCardView } from '../api'
import { gymCardDetailPath } from '../listQuery'
import EntitlementStatusBadge from './EntitlementStatusBadge.vue'

/** 健身卡列表表格；行与名称都可进详情。作废动作只对管理员开放，在详情页确认后执行。 */
defineProps<{ rows: GymCardView[]; clickable?: boolean }>()
const router = useRouter()

function open(cardId: string): void {
  void router.push(gymCardDetailPath(cardId))
}
</script>
