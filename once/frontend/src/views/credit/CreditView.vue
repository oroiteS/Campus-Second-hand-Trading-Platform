<template>
  <div>
    <div class="credit-card" style="margin-bottom: 20px">
      <div style="display: flex; align-items: center; gap: 16px">
        <el-avatar :size="56" :src="userStore.user?.avatar" />
        <div>
          <div style="font-size: 20px; font-weight: 700">{{ userStore.user?.nickname }}</div>
          <div style="margin-top: 4px">
            <el-tag size="small" effect="dark">{{ userStore.user?.credit_level }}</el-tag>
            <span style="margin-left: 12px; font-size: 24px; font-weight: 700">{{ creditScore }} 分</span>
          </div>
        </div>
      </div>
    </div>
    <el-card>
      <template #header>积分流水</template>
      <el-table :data="records" size="small">
        <el-table-column label="变动">
          <template #default="{ row }">
            <span :style="{ color: row.delta >= 0 ? '#67c23a' : '#f56c6c', fontWeight: 700 }">
              {{ row.delta >= 0 ? '+' : '' }}{{ row.delta }}
            </span>
          </template>
        </el-table-column>
        <el-table-column prop="reason" label="原因" />
        <el-table-column prop="ref_type" label="关联对象" />
        <el-table-column prop="created_at" label="时间" />
      </el-table>
      <el-empty v-if="!records.length" description="暂无积分流水" />
    </el-card>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { userApi } from '../../api'
import { useUserStore } from '../../stores/user'

const userStore = useUserStore()
const records = ref([])
const creditScore = computed(() => userStore.user?.credit_score ?? 100)

onMounted(async () => {
  const data = await userApi.creditRecords({ page: 1, size: 50 })
  records.value = data.items
})
</script>