<template>
  <table class="data log-table">
    <thead>
      <tr>
        <th class="c-time" scope="col">时间</th>
        <th class="c-level" scope="col">级别</th>
        <th class="c-op" scope="col">操作</th>
        <th class="c-outcome" scope="col">结果</th>
        <th class="c-actor" scope="col">操作者</th>
        <th class="c-request" scope="col">请求编号</th>
      </tr>
    </thead>
    <tbody>
      <template v-for="entry in rows" :key="`${entry.timestamp}-${entry.operation}-${entry.requestId ?? ''}`">
        <tr
          tabindex="0"
          :aria-expanded="openKey === rowKey(entry)"
          @click="toggle(entry)"
          @keydown.enter.prevent="toggle(entry)"
          @keydown.space.prevent="toggle(entry)"
        >
          <td class="c-time num">{{ formatDateTime(entry.timestamp) }}</td>
          <td class="c-level"><span class="badge" :class="levelClass(entry.level)">{{ entry.level }}</span></td>
          <td class="c-op num">{{ entry.operation }}</td>
          <td class="c-outcome"><span class="badge" :class="outcomeClass(entry.outcome)">{{ outcomeLabel(entry.outcome) }}</span></td>
          <td class="c-actor num">{{ entry.actorId ?? '—' }}</td>
          <td class="c-request num" :title="entry.requestId ?? undefined">{{ shortRequestId(entry.requestId) }}</td>
        </tr>
        <tr v-if="openKey === rowKey(entry)" class="log-detail">
          <td colspan="6">
            <dl>
              <div class="log-detail__row">
                <dt>错误信息</dt>
                <dd>
                  <template v-if="entry.errorType || entry.errorMessage">
                    <span v-if="entry.errorType" class="num">{{ entry.errorType }}</span>
                    <span v-if="entry.errorMessage">{{ entry.errorMessage }}</span>
                  </template>
                  <template v-else>无错误信息</template>
                </dd>
              </div>
              <div class="log-detail__row">
                <dt>调用帧</dt>
                <dd>
                  <span v-if="entry.frames.length === 0">无</span>
                  <span v-for="frame in entry.frames" :key="`${frame.filename}:${frame.lineNumber}`" class="log-detail__frame num">
                    {{ frame.filename }}:{{ frame.lineNumber }} {{ frame.functionName }}
                  </span>
                </dd>
              </div>
              <div v-if="entry.attendanceChange" class="log-detail__row">
                <dt>签到变更</dt>
                <dd>
                  到场状态 {{ attendanceLabel(entry.attendanceChange.before) }} →
                  {{ attendanceLabel(entry.attendanceChange.after) }}<template v-if="entry.attendanceChange.correctedAt">，更正于
                  <span class="num">{{ formatDateTime(entry.attendanceChange.correctedAt) }}</span></template>
                </dd>
              </div>
              <div v-if="entry.truncated" class="log-detail__row">
                <dt>截断</dt>
                <dd>该条日志超过大小上限被截断，内容可能不完整。</dd>
              </div>
            </dl>
          </td>
        </tr>
      </template>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { formatDateTime } from '../../../shared/format'
import type { LogEntryView } from '../api'

/** 条目表格：点击行或在行上按回车 / 空格切换展开详情行；展开行显示错误信息、调用帧、签到变更与截断说明。 */
defineProps<{ rows: LogEntryView[] }>()

const openKey = ref<string | null>(null)

function rowKey(entry: LogEntryView): string {
  return `${entry.timestamp}|${entry.operation}|${entry.requestId ?? ''}|${entry.resultId ?? ''}`
}

function toggle(entry: LogEntryView): void {
  openKey.value = openKey.value === rowKey(entry) ? null : rowKey(entry)
}

/** 级别徽标：ERROR / CRITICAL 用错误色，WARNING 用警告色，其余中性。 */
function levelClass(level: string): string {
  if (level === 'ERROR' || level === 'CRITICAL') return 'badge-err'
  if (level === 'WARNING') return 'badge-warn'
  return 'badge-muted'
}

function outcomeClass(outcome: string): string {
  if (outcome === 'failed') return 'badge-err'
  if (outcome === 'rejected' || outcome === 'unknown') return 'badge-warn'
  return 'badge-muted'
}

function outcomeLabel(outcome: string): string {
  return { success: '成功', rejected: '已拒绝', failed: '失败', unknown: '结果未知' }[outcome] ?? outcome
}

function attendanceLabel(state: 'reserved' | 'checked_in'): string {
  return state === 'reserved' ? '已预约' : '已到场'
}

/** 请求编号空间紧张：表格里显示前 8 位加省略号，完整值在 title 属性里。 */
function shortRequestId(requestId: string | null): string {
  return requestId ? `${requestId.slice(0, 8)}…` : '—'
}
</script>
