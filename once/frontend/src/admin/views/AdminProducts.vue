<template>
  <div>
    <el-card>
      <template #header>
        <div style="display: flex; justify-content: space-between">
          <span>商品审核</span>
          <el-radio-group v-model="status" size="small" @change="load">
            <el-radio-button value="待审核">待审核</el-radio-button>
            <el-radio-button value="在售">已通过</el-radio-button>
            <el-radio-button value="已驳回">已驳回</el-radio-button>
          </el-radio-group>
        </div>
      </template>
      <el-table :data="items" v-loading="loading">
        <el-table-column label="商品" min-width="200">
          <template #default="{ row }">
            <div style="display: flex; align-items: center; gap: 8px">
              <el-image :src="row.images?.[0] ? '/uploads/' + row.images[0] : ''" fit="cover" style="width: 48px; height: 48px" :preview-src-list="row.images.map(i => '/uploads/' + i)" preview-teleported />
              <span>{{ row.title }}</span>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="卖家" prop="seller.nickname" />
        <el-table-column label="分类" prop="category" width="90" />
        <el-table-column label="价格" width="90">
          <template #default="{ row }">¥{{ row.price }}</template>
        </el-table-column>
        <el-table-column prop="submitted_at" label="提交时间" width="170" />
        <el-table-column label="操作" width="180">
          <template #default="{ row }">
            <template v-if="row.status === '待审核'">
              <el-button type="success" size="small" @click="review(row, 'approve')">通过</el-button>
              <el-button type="danger" size="small" @click="openReject(row)">驳回</el-button>
            </template>
            <span v-else-if="row.status === '已驳回'" class="text-muted">原因：{{ row.reject_reason }}</span>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="rejectDialog" title="驳回商品" width="420">
      <el-input v-model="rejectReason" type="textarea" :rows="3" maxlength="200" placeholder="驳回原因（必填）" />
      <template #footer>
        <el-button @click="rejectDialog = false">取消</el-button>
        <el-button type="danger" @click="submitReject">确认驳回</el-button>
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
const status = ref('待审核')
const rejectDialog = ref(false)
const rejectReason = ref('')
const currentRow = ref(null)

async function load() {
  loading.value = true
  try {
    const data = await adminApi.products({ status: status.value, page: 1, size: 20 })
    items.value = data.items
  } finally {
    loading.value = false
  }
}

async function review(row, decision) {
  await adminApi.reviewProduct(row.id, decision)
  ElMessage.success('操作成功')
  load()
}

function openReject(row) {
  currentRow.value = row
  rejectReason.value = ''
  rejectDialog.value = true
}

async function submitReject() {
  if (!rejectReason.value) { ElMessage.warning('请填写驳回原因'); return }
  await adminApi.reviewProduct(currentRow.value.id, 'reject', rejectReason.value)
  rejectDialog.value = false
  ElMessage.success('已驳回')
  load()
}

onMounted(load)
</script>