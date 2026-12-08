<template>
  <NoticeBar variant="warn" :title="title">
    <p>{{ summary }}</p>
    <p>上次提交没有收到明确结果。这里只查询服务端记录，不会重新提交。</p>
    <p v-if="note === 'checking'">正在查询服务端记录…</p>
    <p v-else-if="note === 'missing'">核实不到该请求的结果，请稍后再查或刷新列表。</p>
    <p v-else-if="note === 'failed'">暂时无法查询，请稍后再试。</p>
    <template #actions>
      <button type="button" class="btn btn-secondary" :disabled="note === 'checking'" @click="emit('recheck')">
        {{ note === 'checking' ? '正在查询…' : '再查一次' }}
      </button>
      <button type="button" class="btn btn-quiet" @click="emit('browse')">去列表查看</button>
    </template>
  </NoticeBar>
</template>
<script setup lang="ts">
import NoticeBar from '../../../../shared/components/NoticeBar.vue'

/** 面板的查询说明：checking 正在查；unchecked 还没有查过或查询没有结论；missing 查到「没有结果」（404）；failed 查询本身失败。 */
export type PendingNote = 'checking' | 'unchecked' | 'missing' | 'failed'

/**
 * 结果待核实的说明面板：排课管理页与课次详情页上，一次写请求（创建、取消、结束课次）没有拿到明确结果时出现。
 * 面板只做两件事——「再查一次」只发查询请求，「去列表查看」回到列表核对；不提供重新提交。
 * title 是待核实的操作名（如「排课结果待核实」），summary 复述那次提交的内容与时间。
 */
defineProps<{ title: string; summary: string; note: PendingNote }>()
const emit = defineEmits<{ recheck: []; browse: [] }>()
</script>
