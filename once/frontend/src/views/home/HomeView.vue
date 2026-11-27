<template>
  <div>
    <div class="hero">
      <h1>拾光集市</h1>
      <p>让闲置流转起来，把好物留在校园</p>
    </div>
    <div class="filters">
      <el-input v-model="query.keyword" placeholder="搜索想要的宝贝" clearable style="width: 260px" @keyup.enter="load" />
      <el-select v-model="query.category" placeholder="全部分类" clearable style="width: 140px">
        <el-option v-for="c in enumStore.categories" :key="c" :label="c" :value="c" />
      </el-select>
      <el-select v-model="query.condition" placeholder="成色" clearable style="width: 120px">
        <el-option v-for="c in enumStore.conditions" :key="c" :label="c" :value="c" />
      </el-select>
      <el-select v-model="query.sort" style="width: 130px">
        <el-option label="最新发布" value="newest" />
        <el-option label="价格从低到高" value="price_asc" />
        <el-option label="价格从高到低" value="price_desc" />
      </el-select>
      <el-button type="primary" @click="load">搜索</el-button>
    </div>
    <el-empty v-if="!loading && !products.length" description="暂无在售商品" />
    <div class="grid">
      <el-card v-for="p in products" :key="p.id" class="card" shadow="hover" @click="$router.push(`/products/${p.id}`)">
        <el-image :src="p.cover_image ? '/uploads/' + p.cover_image : '/placeholder.png'" fit="cover" class="img" />
        <div class="title">{{ p.title }}</div>
        <div class="price">¥{{ p.price }}</div>
        <div class="meta">
          <el-tag size="small" type="info">{{ p.condition }}</el-tag>
          <el-tag size="small" type="success">{{ p.trade_mode === 'escrow' ? '担保交易' : '线下交易' }}</el-tag>
        </div>
        <div class="seller">卖家：{{ p.seller?.nickname }} · {{ p.seller?.credit_level }}</div>
      </el-card>
    </div>
    <el-pagination
      v-model:current-page="query.page"
      :page-size="query.size"
      :total="total"
      layout="prev, pager, next"
      style="margin-top: 20px; justify-content: center"
      @current-change="load"
    />
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { productApi } from '../../api'
import { useEnumStore } from '../../stores/enums'
import { metaApi } from '../../api'

const enumStore = useEnumStore()
const products = ref([])
const total = ref(0)
const loading = ref(false)
const query = reactive({ keyword: '', category: '', condition: '', sort: 'newest', page: 1, size: 12 })

async function load() {
  loading.value = true
  try {
    const data = await productApi.list(query)
    products.value = data.items
    total.value = data.total
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (!enumStore.enums) {
    enumStore.setEnums(await metaApi.enums())
  }
  load()
})
</script>

<style scoped>
.hero { text-align: center; padding: 48px 0 32px; }
.hero h1 { font-size: 36px; color: #303133; }
.hero p { color: #909399; margin-top: 8px; }
.filters { display: flex; gap: 12px; margin-bottom: 20px; justify-content: center; flex-wrap: wrap; }
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; }
@media (max-width: 900px) { .grid { grid-template-columns: repeat(2, 1fr); } }
.card { cursor: pointer; }
.img { width: 100%; height: 180px; border-radius: 4px; }
.title { font-weight: 600; margin: 8px 0 4px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.price { color: #f56c6c; font-size: 18px; font-weight: 700; }
.meta { display: flex; gap: 6px; margin: 6px 0; }
.seller { color: #909399; font-size: 12px; }
</style>