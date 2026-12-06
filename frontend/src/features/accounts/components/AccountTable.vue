<template>
  <table class="data">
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
      <tr v-for="account in rows" :key="account.id" tabindex="0" @click="emit('open', account.id)" @keydown.enter="emit('open', account.id)">
        <td class="c-id"><span class="plate num">{{ account.id }}</span></td>
        <td class="c-name">{{ account.username }}</td>
        <td class="c-role">{{ roleLabel(account.role) }}</td>
        <td class="c-status"><AccountStatusBadge :active="account.isActive" /></td>
        <td class="c-link" :class="linkText(account) ? 'num' : 'empty-cell'">{{ linkText(account) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import type { AccountView } from '../api'
import { roleLabel } from '../validation'
import AccountStatusBadge from './AccountStatusBadge.vue'

defineProps<{ rows: AccountView[] }>()
const emit = defineEmits<{ open: [accountId: string] }>()

/** 关联档案列的文案：只显示档案类型与编号（教练档案还没有查询接口，会员姓名在详情面板里查）。 */
function linkText(account: AccountView): string {
  if (account.memberId !== null) return `会员 ${account.memberId}`
  if (account.coachId !== null) return `教练 ${account.coachId}`
  return ''
}
</script>
