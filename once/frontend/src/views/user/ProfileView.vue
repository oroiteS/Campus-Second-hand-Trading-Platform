<template>
  <div style="max-width: 700px; margin: 0 auto">
    <el-card>
      <h3 style="margin-bottom: 20px">个人中心</h3>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="账号">{{ userStore.user?.account }}</el-descriptions-item>
        <el-descriptions-item label="学号">{{ userStore.user?.campus_no }}</el-descriptions-item>
        <el-descriptions-item label="学校">{{ userStore.user?.campus_name }}</el-descriptions-item>
        <el-descriptions-item label="认证状态">
          <el-tag :type="userStore.user?.cert_status === '已认证' ? 'success' : 'warning'">{{ userStore.user?.cert_status }}</el-tag>
          <el-button v-if="userStore.user?.cert_status !== '已认证'" link type="primary" @click="$router.push('/certify')">去认证</el-button>
        </el-descriptions-item>
        <el-descriptions-item label="信用等级">{{ userStore.user?.credit_level }}</el-descriptions-item>
        <el-descriptions-item label="信用积分">{{ userStore.user?.credit_score }}</el-descriptions-item>
      </el-descriptions>
      <el-divider>修改资料</el-divider>
      <el-form :model="form" label-width="80px">
        <el-form-item label="昵称">
          <el-input v-model="form.nickname" maxlength="20" />
        </el-form-item>
        <el-form-item label="联系方式">
          <el-input v-model="form.contact" placeholder="仅对交易对象可见" />
        </el-form-item>
        <el-button type="primary" @click="save">保存修改</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, reactive } from 'vue'
import { ElMessage } from 'element-plus'
import { userApi } from '../../api'
import { useUserStore } from '../../stores/user'

const userStore = useUserStore()
const form = reactive({ nickname: '', contact: '' })

onMounted(async () => {
  if (!userStore.user) {
    const me = await userApi.me()
    userStore.setUser(me)
  }
  form.nickname = userStore.user?.nickname || ''
  form.contact = userStore.user?.contact || ''
})

async function save() {
  const updated = await userApi.updateMe(form)
  userStore.updateUser(updated)
  ElMessage.success('保存成功')
}
</script>