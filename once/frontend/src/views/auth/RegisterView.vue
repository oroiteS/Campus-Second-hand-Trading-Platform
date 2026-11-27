<template>
  <div class="auth-page">
    <el-card class="auth-card" style="max-width: 480px">
      <h2 style="text-align: center; margin-bottom: 20px">注册拾光集市</h2>
      <el-form :model="form" label-width="90px">
        <el-form-item label="账号">
          <el-input v-model="form.account" placeholder="手机号或邮箱" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" placeholder="至少8位，含字母和数字" show-password />
        </el-form-item>
        <el-form-item label="昵称">
          <el-input v-model="form.nickname" maxlength="20" placeholder="不超过20字" />
        </el-form-item>
        <el-divider>校园身份信息</el-divider>
        <el-form-item label="学号">
          <el-input v-model="form.campus_no" placeholder="校园身份编号" />
        </el-form-item>
        <el-form-item label="学校">
          <el-input v-model="form.campus_name" placeholder="所在学校" />
        </el-form-item>
        <el-form-item label="真实姓名">
          <el-input v-model="form.real_name" placeholder="用于实名认证" />
        </el-form-item>
        <el-button type="primary" style="width: 100%" :loading="loading" @click="submit">注册</el-button>
      </el-form>
      <div style="text-align: center; margin-top: 12px">
        <span class="text-muted">已有账号？</span>
        <el-button link type="primary" @click="$router.push('/login')">去登录</el-button>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { authApi } from '../../api'

const router = useRouter()
const form = reactive({ account: '', password: '', nickname: '', campus_no: '', campus_name: '', real_name: '' })
const loading = ref(false)

async function submit() {
  if (!form.account || !form.password || !form.nickname || !form.campus_no || !form.campus_name || !form.real_name) {
    ElMessage.warning('请填写完整信息')
    return
  }
  loading.value = true
  try {
    await authApi.register(form)
    ElMessage.success('注册成功，请完成校园认证')
    router.push('/login')
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.auth-page { display: flex; justify-content: center; padding-top: 40px; }
</style>