<template>
  <div style="max-width: 800px; margin: 0 auto">
    <el-card v-loading="loading">
      <template #header>
        <div style="display: flex; justify-content: space-between; align-items: center">
          <span>订单详情 {{ order?.order_no }}</span>
          <el-button link type="primary" @click="$router.back()">返回</el-button>
        </div>
      </template>
      <template v-if="order">
        <el-steps :active="stepIndex" align-center finish-status="success">
          <el-step title="下单" />
          <el-step title="支付" />
          <el-step title="发货" />
          <el-step title="收货" />
          <el-step title="完成" />
        </el-steps>
        <el-descriptions :column="2" border style="margin: 20px 0">
          <el-descriptions-item label="商品">{{ order.product_summary?.title }}</el-descriptions-item>
          <el-descriptions-item label="金额">¥{{ order.amount }}</el-descriptions-item>
          <el-descriptions-item label="订单状态">
            <el-tag :type="order.status === '已完成' ? 'success' : ''">{{ order.status }}</el-tag>
          </el-descriptions-item>
          <el-descriptions-item label="托管状态">{{ order.escrow_status }}</el-descriptions-item>
          <el-descriptions-item label="对方">{{ order.counter_party?.nickname }}</el-descriptions-item>
          <el-descriptions-item label="创建时间">{{ order.created_at }}</el-descriptions-item>
        </el-descriptions>

        <el-alert
          v-if="order.status === '待支付'"
          title="货款将托管在平台，确认收货后才结算给卖家（担保交易）"
          type="info"
          show-icon
          :closable="false"
          style="margin-bottom: 16px"
        />

        <div style="display: flex; gap: 12px; flex-wrap: wrap">
          <el-button v-if="order.status === '待支付'" type="primary" size="large" @click="doAction('pay')">立即支付</el-button>
          <el-button v-if="order.status === '待支付'" size="large" @click="doAction('cancel')">取消订单</el-button>
          <el-button v-if="order.status === '待发货' && userStore.user?.id === order.seller_id" type="primary" size="large" @click="doAction('ship')">确认发货</el-button>
          <el-button v-if="order.status === '待发货' && role === 'buyer'" size="large" @click="doAction('cancel')">取消订单</el-button>
          <el-button v-if="order.status === '待收货' && role === 'buyer'" type="primary" size="large" @click="doAction('confirm')">确认收货</el-button>
          <el-button v-if="['待发货', '待收货'].includes(order.status) && role === 'buyer'" size="large" @click="refundDialog = true">申请退款</el-button>
          <el-button v-if="order.status === '退款中' && role === 'seller'" type="success" @click="doAction('refundApprove')">同意退款</el-button>
          <el-button v-if="['待收货', '已完成'].includes(order.status) && role === 'buyer'" size="large" @click="disputeDialog = true">售后投诉</el-button>
          <el-button v-if="order.status === '已完成'" type="warning" @click="reviewDialog = true">评价对方</el-button>
        </div>

        <el-divider>资金托管流水</el-divider>
        <el-table :data="order.escrow_flows || []" size="small">
          <el-table-column prop="action" label="操作" />
          <el-table-column label="金额">
            <template #default="{ row }">¥{{ row.amount }}</template>
          </el-table-column>
          <el-table-column prop="from_status" label="原状态" width="100" />
          <el-table-column prop="to_status" label="新状态" width="100" />
          <el-table-column prop="created_at" label="时间" />
        </el-table>
      </template>
    </el-card>

    <el-dialog v-model="refundDialog" title="申请退款" width="420">
      <el-input v-model="refundReason" type="textarea" :rows="3" maxlength="300" placeholder="退款原因" />
      <template #footer>
        <el-button @click="refundDialog = false">取消</el-button>
        <el-button type="primary" @click="doAction('refundApply')">提交申请</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="disputeDialog" title="发起售后投诉" width="420">
      <el-input v-model="disputeReason" type="textarea" :rows="3" maxlength="500" placeholder="投诉原因" />
      <template #footer>
        <el-button @click="disputeDialog = false">取消</el-button>
        <el-button type="primary" @click="doAction('dispute')">提交投诉</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="reviewDialog" title="评价对方" width="420">
      <div style="text-align: center; margin-bottom: 16px">
        <el-rate v-model="reviewScore" />
      </div>
      <el-input v-model="reviewContent" type="textarea" :rows="3" maxlength="300" placeholder="评价内容（选填）" />
      <template #footer>
        <el-button @click="reviewDialog = false">取消</el-button>
        <el-button type="primary" @click="doAction('review')">提交评价</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { orderApi } from '../../api'
import { useUserStore } from '../../stores/user'

const route = useRoute()
const userStore = useUserStore()
const order = ref(null)
const loading = ref(false)
const refundDialog = ref(false)
const disputeDialog = ref(false)
const reviewDialog = ref(false)
const refundReason = ref('')
const disputeReason = ref('')
const reviewScore = ref(5)
const reviewContent = ref('')

const role = computed(() => {
  if (!order.value) return 'buyer'
  return userStore.user?.id === order.value.buyer_id ? 'buyer' : 'seller'
})
const stepIndex = computed(() => {
  const map = { '待支付': 0, '已取消': 0, '待发货': 1, '退款中': 1, '待收货': 2, '已完成': 4, '已退款': 1, '仲裁中': 2 }
  return map[order.value?.status] ?? 0
})

onMounted(async () => {
  loading.value = true
  try {
    order.value = await orderApi.detail(route.params.orderNo)
  } finally {
    loading.value = false
  }
})

async function doAction(action) {
  const no = order.value.order_no
  try {
    if (action === 'pay') {
      await ElMessageBox.confirm(`确认支付 ¥${order.value.amount}？货款将由平台托管。`, '支付确认')
      await orderApi.pay(no)
      ElMessage.success('支付成功，货款已托管')
    } else if (action === 'cancel') {
      await ElMessageBox.confirm('确认取消订单？', '取消确认')
      await orderApi.cancel(no)
      ElMessage.success('订单已取消')
    } else if (action === 'ship') {
      await orderApi.ship(no)
      ElMessage.success('已确认发货')
    } else if (action === 'confirm') {
      await ElMessageBox.confirm('确认收货？确认后货款将结算给卖家（担保交易）。', '收货确认')
      await orderApi.confirm(no)
      ElMessage.success('交易完成，货款已结算')
    } else if (action === 'refundApply') {
      if (!refundReason.value) { ElMessage.warning('请填写退款原因'); return }
      await orderApi.refundApply(no, refundReason.value)
      refundDialog.value = false
      ElMessage.success('退款申请已提交')
    } else if (action === 'refundApprove') {
      await ElMessageBox.confirm('确认同意退款？货款将退回买家。', '退款确认')
      await orderApi.refundDecide(no, true)
      ElMessage.success('已同意退款')
    } else if (action === 'dispute') {
      if (!disputeReason.value) { ElMessage.warning('请填写投诉原因'); return }
      await orderApi.dispute(no, disputeReason.value, [])
      disputeDialog.value = false
      ElMessage.success('投诉已提交，等待平台仲裁')
    } else if (action === 'review') {
      const targetId = role.value === 'buyer' ? order.value.seller_id : order.value.buyer_id
      await orderApi.review(no, { target_user_id: targetId, score: reviewScore.value, content: reviewContent.value || null })
      reviewDialog.value = false
      ElMessage.success('评价成功')
    }
  } catch (e) {
    return
  }
  order.value = await orderApi.detail(no)
}
</script>