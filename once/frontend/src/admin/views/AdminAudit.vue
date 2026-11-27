<template>
  <div>
    <el-card>
      <template #header>审计日志</template>
      <el-table :data="items" v-loading="loading">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="operator_name" label="操作人" />
        <el-table-column prop="action" label="动作" width="160" />
        <el-table-column prop="target_type" label="对象类型" width="110" />
        <el-table-column prop="target_id" label="对象ID" width="90" />
        <el-table-column label="详情" min-width="220">
          <template #default="{ row }">{{ JSON.stringify(row.detail) }}</template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="170" />
      </el-table>
      <el-pagination v-model:current-page="page" :page-size="size" :total="total" layout="prev, pager, next" style="margin-top: 16px; justify-content: center" @current-change="load" />
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { adminApi } from '../../api'

const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(20)
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    const data = await adminApi.auditLogs({ page: page.value, size })
    items.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>