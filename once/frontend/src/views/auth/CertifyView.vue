<template>
  <div style="max-width: 560px; margin: 0 auto">
    <el-card>
      <h3>校园身份认证</h3>
      <el-alert
        v-if="userStore.user?.cert_status === '已认证'"
        title="您已完成校园认证，当前可发布商品与参与交易"
        type="success"
        show-icon
        style="margin-bottom: 16px"
      />
      <el-form :model="form" label-width="90px">
        <el-form-item label="学号">
          <el-input v-model="form.campus_no" :disabled="userStore.user?.cert_status === '已认证'" />
        </el-form-item>
        <el-form-item label="学校">
          <el-input v-model="form.campus_name" :disabled="userStore.user?.cert_status === '已认证'" />
        </el-form-item>
        <el-form-item label="真实姓名">
          <el-input v-model="form.real_name" :disabled="userStore.user?.cert_status === '已认证'" />
        </el-form-item>
        <el-button v-if="userStore.user?.cert_status !== '已认证'" type="primary" :loading="loading" @click="submit">提交认证</el-button>
        <el-button v-else @click="$router.push('/')">返回首页</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { userApi } from '../../api'
import { useUserStore } from '../../stores/user'

const router = useRouter()
const userStore = useUserStore()
const form = reactive({ campus_no: '', campus_name: '', real_name: '' })
const loading = ref(false)

onMounted(async () => {
  if (userStore.user?.cert_status !== '已认证') {
    try {
      const me = await userApi.me()
      userStore.updateUser(me)
    } catch (e) { /* ignore */ }
  }
  form.campus_no = userStore.user?.campus_no || ''
  form.campus_name = userStore.user?.campus_name || ''
  form.real_name = userStore.user?.real_name || ''
})

async function submit() {
  loading.value = true
  try {
    const data = await userApi.certify(form)
    userStore.updateUser({ cert_status: data.cert_status })
    if (data.result === '审核中') {
      ElMessage.success('认证已提交，审核中')
      router.push('/')
    } else {
      ElMessage.error('认证未通过，请检查信息后重试')
    }
  } catch (e) {
    if (e?.message) ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}
</script>