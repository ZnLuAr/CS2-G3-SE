<template>
  <div class="member-card on-dark">
    <div class="member-card__top">
      <span class="member-card__label">会员编号</span>
      <StatusBadge :status="member.status" on-dark />
    </div>
    <div class="member-card__num num">{{ member.id }}</div>
    <div class="member-card__name">{{ member.name }}</div>
    <div class="member-card__since">建档于 <span class="num">{{ formatDate(member.createdAt) || '—' }}</span></div>
    <span class="member-card__barcode" aria-hidden="true"></span>
  </div>
</template>
<script setup lang="ts">
import StatusBadge from '../../../shared/components/StatusBadge.vue'
import { formatDate } from '../../../shared/format'
import type { MemberView } from '../api'

/** 会员卡是实体会员卡的记号：炭黑底、左缘青柠跑道、右下条码纹；条码只是装饰，读屏软件跳过。详情页与建档结果面板共用。 */
defineProps<{ member: MemberView }>()
</script>
