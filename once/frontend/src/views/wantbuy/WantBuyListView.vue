<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
      <h3>求购专区</h3>
      <el-button type="primary" @click="$router.push('/wantbuys/publish')">发布求购</el-button>
    </div>
    <div style="display: flex; gap: 12px; margin-bottom: 16px">
      <el-input v-model="keyword" placeholder="搜索想要的物品" clearable style="width: 260px" @keyup.enter="load" />
      <el-button type="primary" @click="load">搜索</el-button>
    </div>
    <div class="grid">
      <el-card v-for="w in items" :key="w.id" shadow="hover" class="card" @click="$router.push(`/wantbuys/${w.id}`)">
        <div class="title">{{ w.title }}</div>
        <div class="price">预算 ¥{{ w.price_min }} - ¥{{ w.price_max }}</div>
        <div style="margin: 8px 0">
          <el-tag v-if="w.condition" size="small" type="info">{{ w.condition }}</el-tag>
          <el-tag size="small" type="success">{{ w.offer_count }} 个报价</el-tag>
        </div>
        <div class="seller">{{ w.publisher?.nickname }} · {{ w.publisher?.credit_level }}</div>
      </el-card>
    </div>
    <el-empty v-if="!items.length" description="暂无进行中的求购" />
    <el-pagination v-model:current-page="page" :page-size="12" :total="total" layout="prev, pager, next" style="margin-top: 20px; justify-content: center" @current-change="load" />
  </div>
</template>

<script setup>
import { onMounted, ref, reactive } from 'vue'
import { wantbuyApi } from '../../api'

const items = ref([])
const total = ref(0)
const keyword = ref('')
const page = ref(1)

async function load() {
  const data = await wantbuyApi.list({ status: '进行中', keyword: keyword.value, page: page.value, size: 12 })
  items.value = data.items
  total.value = data.total
}

onMounted(load)
</script>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }
@media (max-width: 900px) { .grid { grid-template-columns: repeat(2, 1fr); } }
.card { cursor: pointer; }
.title { font-weight: 600; font-size: 16px; }
.price { color: #409eff; font-weight: 700; margin: 6px 0; }
.seller { color: #909399; font-size: 12px; }
</style>