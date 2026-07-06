<script setup lang="ts">
import { Building2, LockKeyhole, UserRound } from '@lucide/vue'
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { login } from '../api'

const router = useRouter()
const route = useRoute()
const username = ref('admin')
const password = ref('')
const loading = ref(false)
const error = ref('')

async function submit() {
  error.value = ''
  loading.value = true
  try {
    await login(username.value, password.value)
    await router.replace(String(route.query.redirect || '/'))
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : '登录失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-orbit orbit-one" />
    <div class="login-orbit orbit-two" />
    <section class="login-card">
      <div class="login-brand">
        <span><Building2 :size="30" /></span>
        <div><strong>致雅传媒</strong><small>矩阵管理平台</small></div>
      </div>
      <div class="login-copy">
        <h1>欢迎回来</h1>
        <p>登录公司局域网运营工作台</p>
      </div>
      <form @submit.prevent="submit">
        <label><span><UserRound :size="15" /> 用户名</span><input v-model="username" class="input" autocomplete="username" /></label>
        <label><span><LockKeyhole :size="15" /> 密码</span><input v-model="password" class="input" type="password" autocomplete="current-password" placeholder="请输入管理员密码" /></label>
        <div v-if="error" class="error-banner">{{ error }}</div>
        <button class="button primary login-button" :disabled="loading">{{ loading ? '登录中…' : '进入管理平台' }}</button>
      </form>
      <footer>数据与登录会话仅在公司局域网内流转</footer>
    </section>
  </div>
</template>

<style scoped>
.login-page { min-height: 100vh; display: grid; place-items: center; overflow: hidden; position: relative; background: radial-gradient(circle at 50% 0%, #102f4d 0, #071521 42%, #040c14 100%); }
.login-orbit { position: absolute; border: 1px solid rgba(61, 125, 178, .13); border-radius: 50%; }
.orbit-one { width: 720px; height: 720px; }
.orbit-two { width: 980px; height: 980px; }
.login-card { position: relative; width: 390px; padding: 30px; border: 1px solid #23435d; border-radius: 15px; background: linear-gradient(145deg, rgba(14, 34, 53, .96), rgba(7, 21, 34, .96)); box-shadow: 0 40px 100px rgba(0,0,0,.48); }
.login-brand { display: flex; align-items: center; gap: 12px; }
.login-brand > span { width: 47px; height: 47px; display: grid; place-items: center; color: var(--gold); border: 1px solid rgba(216, 163, 59, .35); border-radius: 11px; background: rgba(216, 163, 59, .07); }
.login-brand div { display: grid; }
.login-brand strong { font-size: 18px; letter-spacing: .12em; }
.login-brand small { margin-top: 4px; color: #8f7950; font-size: 10px; letter-spacing: .28em; }
.login-copy { margin: 35px 0 24px; }
.login-copy h1 { margin: 0; font-size: 25px; }
.login-copy p { margin: 8px 0 0; color: var(--muted); font-size: 12px; }
form { display: grid; gap: 16px; }
label { display: grid; gap: 7px; }
label > span { display: flex; align-items: center; gap: 6px; color: #91a5b7; font-size: 11px; }
.input { height: 42px; font-size: 12px; }
.login-button { width: 100%; height: 42px; margin-top: 4px; }
footer { margin-top: 24px; padding-top: 17px; color: #52697d; text-align: center; font-size: 9px; border-top: 1px solid var(--border); }
</style>
