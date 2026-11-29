<template>
  <aside id="app-sidebar" class="rail">
    <!-- 外层随网格行拉伸到文档全高，炭黑底在长页面上不会中断；内层随滚动固定在视口内 -->
    <div class="rail__inner">
      <RouterLink class="brand" to="/"><span class="brand__mark" aria-hidden="true"></span>健身房管理</RouterLink>
      <nav aria-label="功能导航">
        <div v-for="group in groups" :key="group.title">
          <h2>{{ group.title }}</h2>
          <RouterLink v-for="entry in group.entries" :key="entry.path" :to="entry.path" custom v-slot="{ href, navigate }">
            <a
              :href="href"
              :class="{ todo: !entry.implemented }"
              :aria-current="isEntryCurrent(route.path, entry.path) ? 'page' : undefined"
              @click="navigate"
            >{{ entry.title }}</a>
          </RouterLink>
        </div>
      </nav>
    </div>
  </aside>
</template>
<script setup lang="ts">
import { computed } from 'vue'
import { RouterLink, useRoute } from 'vue-router'
import { useAppContext } from '../../app/context'
import { isEntryCurrent, navigationFor } from '../navigation'
import { featureRoutes } from '../../features/routes'

const { auth } = useAppContext()
const route = useRoute()
const groups = computed(() => (auth.actor ? navigationFor(auth.actor.role, featureRoutes) : []))
</script>
