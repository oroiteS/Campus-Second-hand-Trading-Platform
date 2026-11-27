<template>
  <div>
    <h3>我的收藏</h3>
    <el-empty v-if="!items.length" description="还没有收藏任何商品" />
    <div class="grid">
      <el-card v-for="it in items" :key="it.id" shadow="hover" class="card" @click="goDetail(it.product)">
        <el-image :src="it.product.cover_image ? '/uploads/' + it.product.cover_image : '/placeholder.png'" fit="cover" class="img" />
        <div class="title">{{ it.product.title }}</div>
        <div class="price">¥{{ it.product.price }}</div>
        <div class="meta">
          <el-tag v-if="!it.item_valid" type="danger" size="small">已失效</el-tag>
          <el-tag v-else type="success" size="small">有效</el-tag>
          <el-button link type="danger" size="small" @click.stop="remove(it)">移除</el-button>
        </div>
      </el-card>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'
import { favoriteApi } from '../../api'

const router = useRouter()
const items = ref([])

onMounted(async () => {
  const data = await favoriteApi.list({ page: 1, size: 50 })
  items.value = data.items
})

function goDetail(p) {
  router.push(`/products/${p.id}`)
}

async function remove(it) {
  await favoriteApi.remove(it.product.id)
  items.value = items.value.filter(x => x.id !== it.id)
  ElMessage.success('已取消收藏')
}
</script>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-top: 16px; }
@media (max-width: 900px) { .grid { grid-template-columns: repeat(2, 1fr); } }
.card { cursor: pointer; }
.img { width: 100%; height: 160px; }
.title { font-weight: 600; margin: 6px 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.price { color: #f56c6c; font-weight: 700; }
.meta { display: flex; justify-content: space-between; align-items: center; margin-top: 6px; }
</style>