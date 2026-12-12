<template>
  <div class="section-head">
    <h2 :id="titleId" class="section-title">{{ title }}</h2>
    <div class="btns"><slot /></div>
  </div>
</template>
<script setup lang="ts">
/** 分区标题行：标题放 h2，右侧按钮槽放该分区的导出按钮。 */
defineProps<{ title: string; titleId: string }>()
</script>
