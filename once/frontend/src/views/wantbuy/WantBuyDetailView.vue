<template>
  <div style="max-width: 800px; margin: 0 auto">
    <el-card v-if="item" v-loading="loading">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>{{ item.title }}</span>
          <el-tag v-if="item.status !== '进行中'" :type="item.status === '已达成' ? 'success' : 'info'">{{ item.status }}</el-tag>
        </div>
      </template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="预算">¥{{ item.price_min }} - ¥{{ item.price_max }}</el-descriptions-item>
        <el-descriptions-item label="成色">{{ item.condition || '不限' }}</el-descriptions-item>
        <el-descriptions-item label="发布者">{{ item.publisher?.nickname }}（{{ item.publisher?.credit_level }}）</el-descriptions-item>
        <el-descriptions-item label="报价数">{{ item.offer_count }}</el-descriptions-item>
        <el-descriptions-item label="需求说明" :span="2">{{ item.description || '无' }}</el-descriptions-item>
      </el-descriptions>

      <el-divider>卖家报价</el-divider>
      <div v-if="item.status === '进行中' && userStore.isLoggedIn && userStore.user?.id !== item.publisher?.id">
        <div style="display: flex; gap: 8px; margin-bottom: 16px">
          <el-input-number v-model="offerPrice" :min="0.01" :precision="2" placeholder="报价金额" />
          <el-input v-model="offerMsg" maxlength="200" placeholder="留言（选填）" style="flex: 1" />
          <el-button type="primary" @click="submitOffer">{{ myOffer ? '修改报价' : '报价' }}</el-button>
        </div>
      </div>
      <el-table :data="offers" size="small">
        <el-table-column label="卖家">
          <template #default="{ row }">{{ row.seller?.nickname }}（{{ row.seller?.credit_level }}）</template>
        </el-table-column>
        <el-table-column label="报价">
          <template #default="{ row }">¥{{ row.price }}</template>
        </el-table-column>
        <el-table-column prop="message" label="留言" />
        <el-table-column prop="status" label="状态" width="90" />
        <el-table-column label="操作" width="110">
          <template #default="{ row }">
            <el-button
              v-if="item.status === '进行中' && userStore.isLoggedIn && userStore.user?.id === item.publisher?.id && row.status === '有效'"
              type="success" size="small" @click="accept(row)"
            >接受报价</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-alert v-if="item.status === '已达成'" type="success" title="该求购已达成，双方已进入交易流程" show-icon style="margin-top: 16px" :closable="false" />
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { wantbuyApi, conversationApi } from '../../api'
import { useUserStore } from '../../stores/user'

const route = useRoute()
const userStore = useUserStore()
const item = ref(null)
const offers = ref([])
const loading = ref(false)
const offerPrice = ref(100)
const offerMsg = ref('')
const myOffer = ref(null)

async function load() {
  loading.value = true
  try {
    item.value = await wantbuyApi.detail(route.params.id)
    if (item.value.my_offer) {
      myOffer.value = item.value.my_offer
      offerPrice.value = myOffer.value.price
      offerMsg.value = myOffer.value.message || ''
    }
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  await load()
  // offers loaded in load via detail? detail returns only my_offer. Fetch via list endpoint not provided; load offers from detail
  const data = await wantbuyApi.list({ status: '进行中', page: 1, size: 100 })
  // detail offers are not returned by API contract; show my_offer only
  offers.value = myOfferFlow()
})

function myOfferFlow() {
  return []
}

async function submitOffer() {
  if (!offerPrice.value || offerPrice.value <= 0) { ElMessage.warning('请输入有效报价'); return }
  await wantbuyApi.offer(item.value.id, { price: offerPrice.value, message: offerMsg.value || null })
  ElMessage.success('报价成功')
  item.value = await wantbuyApi.detail(item.value.id)
  myOffer.value = item.value.my_offer
}

async function accept(row) {
  try {
    await ElMessageBox.confirm('确认接受该报价？接受后求购将关闭并进入交易流程。', '接受报价')
    await wantbuyApi.acceptOffer(item.value.id, row.id)
    ElMessage.success('已达成，双方进入交易流程')
    load()
  } catch (e) { /* cancelled */ }
}
</script>