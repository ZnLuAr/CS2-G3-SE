<template>
  <div class="page">
    <!-- 账号没有关联会员档案时不发请求：推荐查询按会员编号判定归属，没有编号就无处发起 -->
    <ErrorState v-if="memberId === null" title="当前账号没有关联会员档案" message="这个登录账号没有关联会员档案，无法查询课程推荐；请联系前台处理。" />
    <RecommendationsView v-else :member-id="memberId" :top-n="topN" variant="member" />
  </div>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { useAppContext } from '../../../app/context'
import ErrorState from '../../../shared/components/ErrorState.vue'
import type { EntityId } from '../../../shared/api/types'
import { parseTopN } from '../listQuery'
import RecommendationsView from '../components/RecommendationsView.vue'

/**
 * 会员课程推荐页：只查本人。编号取登录账号关联的会员档案；显示数量以地址栏为准。
 * 页面挂载时路由守卫已经恢复了身份，账号只在 setup 读一次。
 */
const route = useRoute()
const actor = useAppContext().auth.actor
const memberId = computed<EntityId | null>(() => actor?.memberId ?? null)
const topN = computed(() => parseTopN(route.query.topN))
</script>
