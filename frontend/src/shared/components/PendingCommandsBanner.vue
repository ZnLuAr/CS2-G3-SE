<template>
  <NoticeBar v-for="record in pending" :key="record.requestId" variant="warn">
    <p>{{ pendingSpecs[record.operation].label }}：{{ pendingSpecs[record.operation].describe(record.input) }}，提交于 <span class="num">{{ formatShortDateTime(record.savedAt) }}</span>。</p>
    <template #actions>
      <RouterLink class="btn btn-secondary" :to="pendingSpecs[record.operation].href?.(record.input) ?? pendingSpecs[record.operation].path">去处理</RouterLink>
    </template>
  </NoticeBar>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink } from 'vue-router'
import { useAppContext } from '../../app/context'
import { formatShortDateTime } from '../format'
import { usePendingCommands } from '../pendingCommands'
import NoticeBar from './NoticeBar.vue'

/**
 * 跨页横幅：当前账号有待核实记录时，在内容区顶部逐条说明是哪笔业务、何时提交，并给出「去处理」入口。
 * 记录随核实或重试结束被清除后横幅自动消失；横幅不可关闭。账号变化时换成新账号的记录。
 */
const { auth, pendingCommands, pendingSpecs } = useAppContext()
const pending = usePendingCommands(pendingCommands, () => auth.actor?.accountId ?? 'anonymous')
</script>
