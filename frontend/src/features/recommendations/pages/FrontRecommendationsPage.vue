<template>
  <div class="page">
    <!-- 未选会员：整个结果区不渲染，只渲染选会员面板（页面的「空」形态）。
         面板用 v-show 切换：更换会员或重新选择时编号草稿与搜索结果都保留。 -->
    <section v-show="!memberId" class="rec-picker-host">
      <MemberPicker @select="selectMember" />
    </section>
    <template v-if="memberId">
      <!-- 会员不存在时上下文行只报编号：换会员的出口只留状态卡里的「重新选择会员」 -->
      <p class="rec-member">
        会员 <span class="plate num">{{ memberId }}</span>
        <button v-if="!memberMissing" type="button" class="btn btn-secondary" @click="clearMember">更换会员</button>
      </p>
      <RecommendationsView :member-id="memberId" :top-n="topN" variant="front" @reselect="clearMember" @member-missing="onMemberMissing" />
    </template>
  </div>
</template>
<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import type { EntityId } from '../../../shared/api/types'
import { parseMemberId, parseTopN, toLocationQuery } from '../listQuery'
import MemberPicker from '../components/MemberPicker.vue'
import RecommendationsView from '../components/RecommendationsView.vue'

/**
 * 前台课程推荐页：先选会员（输入编号或按姓名搜索），再查该会员的推荐。
 * 目标会员与显示数量都以地址栏为准；更换会员清掉编号回到面板态，草稿保留在面板里。
 */
const route = useRoute()
const router = useRouter()
const memberId = computed<EntityId | null>(() => {
  const parsed = parseMemberId(route.query.memberId)
  return parsed === '' ? null : parsed
})
const topN = computed(() => parseTopN(route.query.topN))

/** 目标会员不存在（查询 404）时，上下文行让位给状态卡里的「重新选择会员」。 */
const memberMissing = ref(false)

/** 回到面板态（编号清空）时复位：下一个会员的查询从「没有结论」开始。 */
watch(memberId, () => { memberMissing.value = false })

function onMemberMissing(missing: boolean): void {
  memberMissing.value = missing
}

/** 面板点「查询推荐」或搜索结果点「选择」：编号写进地址栏，显示数量沿用地址栏当前值。 */
function selectMember(id: EntityId): void {
  void router.replace({ query: toLocationQuery({ memberId: id, topN: topN.value }) })
}

/** 回到面板态：地址栏去掉会员编号（显示数量保留）。 */
function clearMember(): void {
  void router.replace({ query: toLocationQuery({ memberId: '', topN: topN.value }) })
}
</script>
