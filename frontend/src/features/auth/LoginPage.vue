<template>
  <main id="main-content" class="login-page" tabindex="-1">
    <section class="login-intro">
      <h1><RouterLink class="login-brand" to="/">健身房管理系统</RouterLink></h1>
      <p>会员、教练、前台与管理员都在这里登录。<span class="login-intro-more">登录后预约课程、查看课表与体测记录，或办理建档、签到与日常管理。</span></p>
    </section>
    <section class="login-form-panel" aria-labelledby="login-title">
      <h2 id="login-title">登录账号</h2>
      <p>使用分配给你的账号登录。</p>
      <form class="login-form" @submit.prevent="submit">
        <label for="username">账号</label>
        <input id="username" v-model="username" class="input" name="username" autocomplete="username" required minlength="3" maxlength="50" :disabled="pending" />
        <label for="password">密码</label>
        <input id="password" v-model="password" class="input" name="password" type="password" autocomplete="current-password" required minlength="6" maxlength="32" :disabled="pending" />
        <p v-if="error" class="form-error" role="alert">{{ error }}</p>
        <button type="submit" class="btn btn-primary" :disabled="pending">{{ pending ? '正在登录…' : '登录' }}</button>
      </form>
    </section>
  </main>
</template>
<script setup lang="ts">
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import axios from 'axios'
import { useAppContext } from '../../app/context'
import { roleHome } from '../../shared/navigation'
import { toApiError } from '../../shared/api/errors'
import { validateLogin } from './validation'

const { auth } = useAppContext()
const router = useRouter()
const username = ref('')
const password = ref('')
const pending = ref(false)
const error = ref<string | null>(null)

async function submit(): Promise<void> {
  if (pending.value) return
  error.value = validateLogin({ username: username.value, password: password.value })
  if (error.value) return
  pending.value = true
  try {
    await auth.login({ username: username.value, password: password.value })
    if (auth.actor) await router.replace(roleHome[auth.actor.role])
  } catch (failure) {
    if (!axios.isCancel(failure)) error.value = toApiError(failure).message
  } finally {
    pending.value = false
    password.value = ''
  }
}
</script>
