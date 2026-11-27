<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
      <h3>我的订单</h3>
      <div style="display: flex; gap: 8px">
        <el-radio-group v-model="role" @change="load">
          <el-radio-button value="buyer">我买到的</el-radio-button>
          <el-radio-button value="seller">我卖出的</el-radio-button>
        </el-radio-group>
        <el-select v-model="status" clearable placeholder="全部状态" style="width: 140px" @change="load">
          <el-option v-for="s in enumStore.orderStatus" :key="s" :label="s" :value="s" />
        </el-select>
      </div>
    </div>
    <el-table :data="orders" v-loading="loading">
      <el-table-column label="订单号" prop="order_no" width="180" />
      <el-table-column label="商品" min-width="180">
        <template #default="{ row }">
          <div style="display: flex; align-items: center; gap: 8px">
            <el-image :src="row.product_summary?.cover_image ? '/uploads/' + row.product_summary.cover_image : ''" fit="cover" style="width: 40px; height: 40px" />
            <span>{{ row.product_summary?.title }}</span>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="金额" width="110">
        <template #default="{ row }">¥{{ row.amount }}</template>
      </el-table-column>
      <el-table-column label="状态" width="90">
        <template #default="{ row }">
          <el-tag :type="statusType(row.status)">{{ row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="托管状态" width="100">
        <template #default="{ row }">{{ row.escrow_status }}</template>
      </el-table-column>
      <el-table-column label="对方" min-width="110">
        <template #default="{ row }">{{ row.counter_party?.nickname }}</template>
      </el-table-column>
      <el-table-column label="操作" width="120">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push(`/orders/${row.order_no}`)">查看详情</el-button>
        </template>
      </el-table-column>
    </el-table>
    <el-pagination v-model:current-page="page" :page-size="size" :total="total" layout="prev, pager, next" style="margin-top: 16px; justify-content: center" @current-change="load" />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { orderApi, metaApi } from '../../api'
import { useEnumStore } from '../../stores/enums'

const enumStore = useEnumStore()
const orders = ref([])
const total = ref(0)
const loading = ref(false)
const role = ref('buyer')
const status = ref('')
const page = ref(1)
const size = ref(10)

function statusType(s) {
  const map = { '已完成': 'success', '已取消': 'info', '已退款': 'warning', '退款中': 'warning', '仲裁中': 'danger', '待支付': '', '待发货': '', '待收货': 'primary' }
  return map[s] || ''
}

async function load() {
  loading.value = true
  try {
    const data = await orderApi.list({ role: role.value, status: status.value || undefined, page: page.value, size })
    orders.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (!enumStore.enums) enumStore.setEnums(await metaApi.enums())
  load()
})
</script>