<template>
  <div>
    <el-card>
      <template #header>
        <div style="display: flex; gap: 12px">
          <span style="line-height: 32px">用户管理</span>
          <el-input v-model="keyword" placeholder="搜索昵称/账号" clearable style="width: 200px" @keyup.enter="load" />
          <el-select v-model="status" clearable placeholder="全部状态" style="width: 130px" @change="load">
            <el-option label="正常" value="正常" />
            <el-option label="禁用" value="禁用" />
          </el-select>
          <el-button type="primary" @click="load">查询</el-button>
        </div>
      </template>
      <el-table :data="items" v-loading="loading">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="account" label="账号" width="160" />
        <el-table-column prop="nickname" label="昵称" />
        <el-table-column prop="campus_name" label="学校" />
        <el-table-column prop="cert_status" label="认证" width="90" />
        <el-table-column prop="credit_level" label="信用等级" width="90" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.account_status === '禁用' ? 'danger' : 'success'">{{ row.account_status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160">
          <template #default="{ row }">
            <el-button size="small" @click="openDetail(row)">详情</el-button>
            <el-button v-if="row.account_status !== '禁用'" type="danger" size="small" @click="changeStatus(row, 'disable')">禁用</el-button>
            <el-button v-else type="success" size="small" @click="changeStatus(row, 'enable')">解禁</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-drawer v-model="detailVisible" title="用户详情" size="420">
      <el-descriptions v-if="detail" :column="1" border>
        <el-descriptions-item label="ID">{{ detail.id }}</el-descriptions-item>
        <el-descriptions-item label="账号">{{ detail.account }}</el-descriptions-item>
        <el-descriptions-item label="昵称">{{ detail.nickname }}</el-descriptions-item>
        <el-descriptions-item label="学校">{{ detail.campus_name }}</el-descriptions-item>
        <el-descriptions-item label="学号">{{ detail.campus_no }}</el-descriptions-item>
        <el-descriptions-item label="认证状态">{{ detail.cert_status }}</el-descriptions-item>
        <el-descriptions-item label="信用等级">{{ detail.credit_level }}（{{ detail.credit_score }}分）</el-descriptions-item>
        <el-descriptions-item label="交易统计">卖出{{ detail.trade_stats?.sell_count }} · 买入{{ detail.trade_stats?.buy_count }}</el-descriptions-item>
      </el-descriptions>
    </el-drawer>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { adminApi } from '../../api'

const items = ref([])
const loading = ref(false)
const keyword = ref('')
const status = ref('')
const detailVisible = ref(false)
const detail = ref(null)

async function load() {
  loading.value = true
  try {
    const data = await adminApi.users({ keyword: keyword.value, status: status.value, page: 1, size: 20 })
    items.value = data.items
  } finally {
    loading.value = false
  }
}

async function openDetail(row) {
  detail.value = await adminApi.userDetail(row.id)
  detailVisible.value = true
}

async function changeStatus(row, action) {
  let reason = ''
  try {
    const { value } = await ElMessageBox.prompt(`请输入${action === 'disable' ? '禁用' : '解禁'}原因`, '操作确认')
    reason = value
  } catch (e) { return }
  await adminApi.userStatus(row.id, action, reason)
  ElMessage.success('操作成功')
  load()
}

onMounted(load)
</script>