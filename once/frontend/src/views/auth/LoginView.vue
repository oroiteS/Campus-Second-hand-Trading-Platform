<template>
  <div class="auth-page">
    <el-card class="auth-card" style="max-width: 420px">
      <h2 style="text-align: center; margin-bottom: 20px">登录拾光集市</h2>
      <el-form :model="form" label-width="0">
        <el-form-item>
          <el-input v-model="form.account" placeholder="手机号 / 邮箱" size="large" />
        </el-form-item>
        <el-form-item>
          <el-input v-model="form.password" type="password" placeholder="密码" size="large" show-password @keyup.enter="submit" />
        </el-form-item>
        <el-alert v-if="errorMsg" :title="errorMsg" type="error" show-icon style="margin-bottom: 16px" />
        <el-button type="primary" size="large" style="width: 100%" :loading="loading" @click="submit">登录</el-button>
      </el-form>
      <div style="text-align: center; margin-top: 16px">
        <span class="text-muted">还没有账号？</span>
        <el-button link type="primary" @click="$router.push('/register')">立即注册</el-button>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authApi } from '../../api'
import { useUserStore } from '../../stores/user'
import { resetSockets } from '../../api/socket'

const router = useRouter()
const userStore = useUserStore()
const form = reactive({ account: '', password: '' })
const loading = ref(false)
const errorMsg = ref('')

async function submit() {
  if (!form.account || !form.password) return
  loading.value = true
  errorMsg.value = ''
  try {
    const data = await authApi.login(form)
    userStore.setTokens(data.access_token, data.refresh_token)
    userStore.setUser(data.user)
    resetSockets()
    ElMessage.success('登录成功')
    router.push('/')
  } catch (e) {
    errorMsg.value = e?.message || '登录失败'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page { display: flex; justify-content: center; padding-top: 60px; }
</style>