<template>
  <table class="data data--row-click">
    <thead>
      <tr>
        <th class="c-id" scope="col">会员编号</th>
        <th class="c-name" scope="col">姓名</th>
        <th class="c-phone" scope="col">联系方式</th>
        <th class="c-status" scope="col">状态</th>
        <th class="c-created" scope="col">建档时间</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="member in rows" :key="member.id" @click="router.push(memberDetailPath(member.id))">
        <td class="c-id"><MemberPlate :id="member.id" /></td>
        <td class="c-name"><RouterLink class="name" :to="memberDetailPath(member.id)" @click.stop>{{ member.name }}</RouterLink></td>
        <td class="c-phone" :class="member.phone ? 'num' : 'empty-cell'">{{ maskPhone(member.phone) }}</td>
        <td class="c-status"><StatusBadge :status="member.status" /></td>
        <td class="c-created num">{{ formatDateTime(member.createdAt) }}</td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { RouterLink, useRouter } from 'vue-router'
import StatusBadge from '../../../shared/components/StatusBadge.vue'
import { formatDateTime, maskPhone } from '../../../shared/format'
import type { MemberView } from '../api'
import { memberDetailPath } from '../listQuery'
import MemberPlate from './MemberPlate.vue'

defineProps<{ rows: MemberView[] }>()
const router = useRouter()
</script>
