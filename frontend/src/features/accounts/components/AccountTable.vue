<template>
  <!-- tabindex="-1"：收起详情面板后触发行已不在文档里（翻页、筛选变化）时，焦点回到表格兜底；account-table 供样式分节限定到账号表格；
       data--row-click 让可点开详情的行显示手形光标 -->
  <table ref="table" class="data data--row-click account-table" tabindex="-1">
    <thead>
      <tr>
        <th class="c-id" scope="col">账号编号</th>
        <th class="c-name" scope="col">用户名</th>
        <th class="c-role" scope="col">角色</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-link" scope="col">关联档案</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="account in rows" :key="account.id" tabindex="0" @click="openRow(account, $event)" @keydown.enter="openRow(account, $event)">
        <td class="c-id"><span class="plate num">{{ account.id }}</span></td>
        <td class="c-name">{{ account.username }}</td>
        <td class="c-role">{{ roleLabel(account.role) }}</td>
        <td class="c-status"><AccountStatusBadge :active="account.isActive" /></td>
        <td class="c-link" :class="linkText(account) ? 'num' : 'empty-cell'">{{ linkText(account) || '—' }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import type { AccountView } from '../api'
import { focusBelowTopbar } from '../../../shared/focus'
import { roleLabel } from '../validation'
import AccountStatusBadge from './AccountStatusBadge.vue'

defineProps<{ rows: AccountView[] }>()
const emit = defineEmits<{ open: [accountId: string, row: HTMLElement | null] }>()

const table = ref<HTMLTableElement | null>(null)

/** 收起详情面板后的焦点兜底：触发行不在文档里时由列表页调用，表格上沿留在吸顶顶栏下方。 */
function focusTable(): void {
  if (table.value) focusBelowTopbar(table.value)
}
defineExpose({ focusTable })

/** 关联档案列的文案：只显示档案类型与编号（教练档案还没有查询接口，会员姓名在详情面板里查）。 */
function linkText(account: AccountView): string {
  if (account.memberId !== null) return `会员 ${account.memberId}`
  if (account.coachId !== null) return `教练 ${account.coachId}`
  return ''
}

/** 行点击与回车都把触发行元素一起交给页面：收起面板后焦点要回到这一行。 */
function openRow(account: AccountView, event: Event): void {
  emit('open', account.id, event.currentTarget as HTMLElement | null)
}
</script>
