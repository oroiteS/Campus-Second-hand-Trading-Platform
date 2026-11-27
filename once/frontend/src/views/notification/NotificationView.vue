<template>
  <div style="max-width: 700px; margin: 0 auto">
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px">
      <h3>通知中心</h3>
      <el-button link type="primary" @click="readAll">全部已读</el-button>
    </div>
    <el-card v-for="n in items" :key="n.id" :class="{ unread: !n.is_read }" style="margin-bottom: 8px">
      <div style="display: flex; justify-content: space-between">
        <span style="font-weight: 600">
          <el-tag size="small" type="info" style="margin-right: 8px">{{ typeLabel(n.type) }}</el-tag>
          {{ n.title }}
        </span>
        <span class="text-muted">{{ n.created_at }}</span>
      </div>
      <div style="margin-top: 8px; color: #606266">{{ n.content }}</div>
    </el-card>
    <el-empty v-if="!items.length" description="暂无通知" />
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { notificationApi } from '../../api'
import { useNotificationStore } from '../../stores/notify'

const notifyStore = useNotificationStore()
const items = ref([])

function typeLabel(t) {
  const map = { order: '交易', product: '商品', chat: '聊天', credit: '信用', dispute: '纠纷', system: '系统' }
  return map[t] || t
}

onMounted(async () => {
  const data = await notificationApi.list({ page: 1, size: 50 })
  items.value = data.items
  notifyStore.setUnread(0)
})

async function readAll() {
  await notificationApi.read(null)
  items.value.forEach(n => n.is_read = true)
}
</script>

<style scoped>
.unread { border-left: 3px solid #409eff; }
</style>