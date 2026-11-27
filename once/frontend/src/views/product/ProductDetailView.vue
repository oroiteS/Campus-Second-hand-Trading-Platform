<template>
  <div style="max-width: 900px; margin: 0 auto">
    <el-card v-if="product">
      <el-row :gutter="24">
        <el-col :span="12">
          <el-carousel height="360px" v-if="product.images.length">
            <el-carousel-item v-for="img in product.images" :key="img">
              <el-image :src="'/uploads/' + img" fit="cover" style="width: 100%; height: 100%" />
            </el-carousel-item>
          </el-carousel>
          <el-empty v-else description="暂无图片" />
        </el-col>
        <el-col :span="12">
          <h2>{{ product.title }}</h2>
          <div class="price">¥{{ product.price }}</div>
          <div style="margin: 12px 0">
            <el-tag>{{ product.category }}</el-tag>
            <el-tag type="info">{{ product.condition }}</el-tag>
            <el-tag :type="product.trade_mode === 'escrow' ? 'success' : 'warning'">
              {{ product.trade_mode === 'escrow' ? '担保交易' : '线下交易' }}
            </el-tag>
            <el-tag v-if="product.status === '已售出'" type="danger">已售出</el-tag>
            <el-tag v-else-if="product.status === '已下单'" type="danger">已被下单</el-tag>
          </div>
          <div class="seller-box" @click="$router.push(`/user/${product.seller.id}`)">
            <el-avatar :size="36" :src="product.seller.avatar" />
            <div style="margin-left: 10px">
              <div>{{ product.seller.nickname }}</div>
              <el-tag size="small" type="warning">{{ product.seller.credit_level }}</el-tag>
            </div>
          </div>
          <el-descriptions :column="1" style="margin-top: 16px">
            <el-descriptions-item label="描述">{{ product.description }}</el-descriptions-item>
            <el-descriptions-item label="发布时间">{{ product.created_at }}</el-descriptions-item>
          </el-descriptions>
          <div style="margin-top: 20px; display: flex; gap: 12px">
            <template v-if="userStore.isLoggedIn && userStore.user?.id !== product.seller.id">
              <el-button
                type="primary"
                size="large"
                :disabled="product.status !== '在售'"
                @click="createOrder"
              >立即购买</el-button>
              <el-button size="large" @click="contactSeller">联系卖家</el-button>
              <el-button
                :type="isFav ? 'warning' : 'default'"
                :icon="isFav ? 'StarFilled' : 'Star'"
                @click="toggleFav"
              >{{ isFav ? '已收藏' : '收藏' }}</el-button>
            </template>
            <el-alert v-if="product.status === '已售出'" title="商品已售出" type="info" show-icon :closable="false" style="width: 100%" />
          </div>
        </el-col>
      </el-row>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { productApi, favoriteApi, orderApi, conversationApi } from '../../api'
import { useUserStore } from '../../stores/user'

const route = useRoute()
const router = useRouter()
const userStore = useUserStore()
const product = ref(null)
const isFav = ref(false)

onMounted(async () => {
  const data = await productApi.detail(route.params.id)
  product.value = data
  isFav.value = !!data.is_favorite
})

async function toggleFav() {
  if (!userStore.isLoggedIn) { ElMessage.warning('请先登录'); return }
  if (isFav.value) {
    await favoriteApi.remove(product.value.id)
    isFav.value = false
  } else {
    await favoriteApi.add(product.value.id)
    isFav.value = true
  }
}

async function contactSeller() {
  if (!userStore.isLoggedIn) { ElMessage.warning('请先登录'); return }
  const res = await conversationApi.create({ product_id: product.value.id, peer_user_id: product.value.seller.id })
  router.push({ name: 'chat', query: { conv: res.conversation_id } })
}

async function createOrder() {
  try {
    await ElMessageBox.confirm('确认下单？货款将由平台担保托管，确认收货后才结算给卖家。', '担保交易确认')
    const data = await orderApi.create(product.value.id)
    ElMessage.success('下单成功')
    router.push(`/orders/${data.order.order_no}`)
  } catch (e) {
    if (e === 'cancel') return
  }
}
</script>

<style scoped>
.price { color: #f56c6c; font-size: 28px; font-weight: 700; margin: 8px 0; }
.seller-box { display: flex; align-items: center; cursor: pointer; margin: 12px 0; }
</style>