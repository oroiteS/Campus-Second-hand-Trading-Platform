<template>
  <div>
    <el-card>
      <template #header>运营统计</template>
      <div style="display: flex; gap: 12px; margin-bottom: 20px">
        <el-date-picker v-model="range" type="daterange" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" />
        <el-button type="primary" @click="load">刷新</el-button>
      </div>
      <el-row :gutter="16">
        <el-col :span="6"><el-statistic title="用户总数" :value="stats.users?.total || 0" /></el-col>
        <el-col :span="6"><el-statistic title="商品总数" :value="stats.products?.total || 0" /></el-col>
        <el-col :span="6"><el-statistic title="订单总数" :value="stats.orders?.total || 0" /></el-col>
        <el-col :span="6"><el-statistic title="交易金额" :value="stats.orders?.amount_sum || 0" :precision="2" /></el-col>
      </el-row>
      <el-divider />
      <div style="display: flex; gap: 16px; flex-wrap: wrap">
        <el-card shadow="never" style="flex: 1; min-width: 260px">
          <template #header>商品状态</template>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item label="待审核">{{ stats.products?.pending || 0 }}</el-descriptions-item>
            <el-descriptions-item label="在售">{{ stats.products?.approved || 0 }}</el-descriptions-item>
            <el-descriptions-item label="已驳回">{{ stats.products?.rejected || 0 }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
        <el-card shadow="never" style="flex: 1; min-width: 260px">
          <template #header>订单状态分布</template>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item v-for="(val, key) in stats.orders?.status_breakdown || {}" :key="key" :label="key">{{ val }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
        <el-card shadow="never" style="flex: 1; min-width: 260px">
          <template #header>其他指标</template>
          <el-descriptions :column="1" border size="small">
            <el-descriptions-item label="进行中纠纷">{{ stats.disputes?.pending || 0 }}</el-descriptions-item>
            <el-descriptions-item label="消息总数">{{ stats.activity?.new_messages || 0 }}</el-descriptions-item>
            <el-descriptions-item label="日活">{{ stats.activity?.dau || 0 }}</el-descriptions-item>
          </el-descriptions>
        </el-card>
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { adminApi } from '../../api'

const range = ref([])
const stats = ref({})

async function load() {
  const params = {}
  if (range.value?.length) {
    params.start_date = range.value[0]
    params.end_date = range.value[1]
  }
  stats.value = await adminApi.stats(params)
}

onMounted(load)
</script>