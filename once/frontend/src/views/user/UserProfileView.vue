<template>
  <div style="max-width: 700px; margin: 0 auto">
    <el-card v-if="profile">
      <div style="display: flex; align-items: center; gap: 16px">
        <el-avatar :size="64" :src="profile.avatar">{{ profile.nickname?.[0] }}</el-avatar>
        <div>
          <h3>{{ profile.nickname }}</h3>
          <el-tag size="small" type="warning">{{ profile.credit_level }}</el-tag>
          <span style="margin-left: 8px" class="text-muted">信用积分 {{ profile.credit_score }}</span>
          <div v-if="profile.cert_status === '已认证'" class="text-muted" style="margin-top: 4px">✓ 校园身份已认证</div>
        </div>
      </div>
      <el-descriptions :column="3" style="margin-top: 20px">
        <el-descriptions-item label="卖出">{{ profile.trade_stats?.sell_count }}</el-descriptions-item>
        <el-descriptions-item label="买入">{{ profile.trade_stats?.buy_count }}</el-descriptions-item>
        <el-descriptions-item label="好评率">{{ profile.trade_stats?.avg_rating ?? '-' }}</el-descriptions-item>
      </el-descriptions>
      <el-divider>收到的评价</el-divider>
      <div v-for="r in reviews" :key="r.id" style="padding: 8px 0; border-bottom: 1px solid #f0f2f5">
        <el-rate :model-value="r.score" disabled size="small" />
        <div style="margin-top: 4px">{{ r.content }}</div>
        <div class="text-muted">{{ r.reviewer?.nickname }} · {{ r.created_at }}</div>
      </div>
      <el-empty v-if="!reviews.length" description="暂无评价" />
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { userApi } from '../../api'

const route = useRoute()
const profile = ref(null)
const reviews = ref([])

onMounted(async () => {
  profile.value = await userApi.profile(route.params.id)
  const data = await userApi.reviews(route.params.id, { page: 1, size: 20 })
  reviews.value = data.items
})
</script>