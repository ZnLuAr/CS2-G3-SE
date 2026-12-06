<template>
  <table class="data data--plain">
    <thead>
      <tr>
        <th class="c-id" scope="col">编号</th>
        <th class="c-desc" scope="col">故障描述</th>
        <th class="c-reported" scope="col">报修时间</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-resolved" scope="col">完成时间</th>
        <th class="c-action" scope="col">操作</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="record in rows" :key="record.id">
        <td class="c-id"><span class="plate num">{{ record.id }}</span></td>
        <td class="c-desc"><span class="cell-wrap">{{ record.description }}</span></td>
        <td class="c-reported">
          <span class="num">{{ formatDateTime(record.reportedAt) }}</span>
          <span class="cell-note">报修人账号 <span class="num">{{ record.operatorId }}</span></span>
        </td>
        <td class="c-status">
          <span v-if="record.resolvedAt === null" class="badge badge-warn">未完成</span>
          <span v-else class="badge badge-ok">已完成</span>
        </td>
        <td class="c-resolved">
          <template v-if="record.resolvedAt !== null">
            <span class="num">{{ formatDateTime(record.resolvedAt) }}</span>
            <span v-if="record.resolvedBy !== null" class="cell-note">处理人账号 <span class="num">{{ record.resolvedBy }}</span></span>
          </template>
          <span v-else class="empty-cell">—</span>
        </td>
        <!-- 完成维修的入口随管理员动作一起接入；接入前未完成记录行的操作列显示占位。 -->
        <td class="c-action"><span class="empty-cell">—</span></td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { formatDateTime } from '../../../shared/format'
import type { MaintenanceView } from '../api'

/** 维修记录表：行不可点、无悬停高亮（data--plain），只有管理员在器械详情页里看到。 */
defineProps<{ rows: MaintenanceView[] }>()
</script>
