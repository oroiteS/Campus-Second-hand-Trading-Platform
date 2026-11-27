<template>
  <div style="max-width: 560px; margin: 0 auto">
    <el-card>
      <h3 style="margin-bottom: 20px">发布求购</h3>
      <el-form :model="form" label-width="90px">
        <el-form-item label="想买什么" required>
          <el-input v-model="form.title" maxlength="50" show-word-limit placeholder="目标物品名称" />
        </el-form-item>
        <el-form-item label="预算区间">
          <div style="display: flex; gap: 8px; align-items: center">
            <el-input-number v-model="form.price_min" :min="0.01" :precision="2" />
            <span>-</span>
            <el-input-number v-model="form.price_max" :min="0.01" :precision="2" />
          </div>
        </el-form-item>
        <el-form-item label="期望成色">
          <el-select v-model="form.condition" clearable placeholder="不限" style="width: 200px">
            <el-option v-for="c in enumStore.conditions" :key="c" :label="c" :value="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="需求说明">
          <el-input v-model="form.description" type="textarea" :rows="3" maxlength="500" show-word-limit />
        </el-form-item>
        <el-button type="primary" :loading="loading" @click="submit">发布求购</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { wantbuyApi, metaApi } from '../../api'
import { useEnumStore } from '../../stores/enums'

const router = useRouter()
const enumStore = useEnumStore()
const loading = ref(false)
const form = reactive({ title: '', price_min: 100, price_max: 1000, condition: '', description: '' })

onMounted(async () => {
  if (!enumStore.enums) enumStore.setEnums(await metaApi.enums())
})

async function submit() {
  if (!form.title) { ElMessage.warning('请输入要购买的物品'); return }
  if (form.price_min > form.price_max) { ElMessage.warning('预算下限不能大于上限'); return }
  loading.value = true
  try {
    await wantbuyApi.create({ ...form, condition: form.condition || null, description: form.description || null })
    ElMessage.success('求购已发布')
    router.push('/wantbuys')
  } finally {
    loading.value = false
  }
}
</script>