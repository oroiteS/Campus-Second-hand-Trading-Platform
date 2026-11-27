<template>
  <div>
    <el-card>
      <template #header>纠纷仲裁</template>
      <el-table :data="items" v-loading="loading">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="order_no" label="订单号" width="170" />
        <el-table-column prop="reason" label="投诉原因" min-width="200" show-overflow-tooltip />
        <el-table-column label="申请人" prop="applicant.nickname" />
        <el-table-column prop="status" label="状态" width="90" />
        <el-table-column prop="created_at" label="时间" width="170" />
        <el-table-column label="操作" width="120">
          <template #default="{ row }">
            <el-button v-if="row.status === '待仲裁'" type="primary" size="small" @click="openArbitrate(row)">仲裁</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="arbDialog" title="纠纷仲裁" width="520">
      <template v-if="current">
        <el-descriptions :column="1" border style="margin-bottom: 16px">
          <el-descriptions-item label="订单号">{{ current.order_no }}</el-descriptions-item>
          <el-descriptions-item label="金额">¥{{ current.amount }}</el-descriptions-item>
          <el-descriptions-item label="投诉原因">{{ current.reason }}</el-descriptions-item>
        </el-descriptions>
        <el-form label-width="90px">
          <el-form-item label="裁决" required>
            <el-radio-group v-model="decision">
              <el-radio value="support_buyer">支持买家（退款）</el-radio>
              <el-radio value="support_seller">支持卖家（结算）</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="意见" required>
            <el-input v-model="comment" type="textarea" :rows="3" maxlength="500" />
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <el-button @click="arbDialog = false">取消</el-button>
        <el-button type="primary" @click="submitArbitrate">确认裁决</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { adminApi } from '../../api'

const items = ref([])
const loading = ref(false)
const arbDialog = ref(false)
const current = ref(null)
const decision = ref('support_buyer')
const comment = ref('')

async function load() {
  loading.value = true
  try {
    const data = await adminApi.disputes({ status: '待仲裁', page: 1, size: 20 })
    items.value = data.items
  } finally {
    loading.value = false
  }
}

async function openArbitrate(row) {
  current.value = await adminApi.disputeDetail(row.id)
  decision.value = 'support_buyer'
  comment.value = ''
  arbDialog.value = true
}

async function submitArbitrate() {
  if (!comment.value) { ElMessage.warning('请填写仲裁意见'); return }
  await adminApi.arbitrate(current.value.id, decision.value, comment.value)
  arbDialog.value = false
  ElMessage.success('仲裁完成')
  load()
}

onMounted(load)
</script>