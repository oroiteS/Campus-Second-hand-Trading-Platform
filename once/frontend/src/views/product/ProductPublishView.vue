<template>
  <div style="max-width: 700px; margin: 0 auto">
    <el-card>
      <h3 style="margin-bottom: 20px">发布闲置商品</h3>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="标题" prop="title">
          <el-input v-model="form.title" maxlength="50" show-word-limit placeholder="商品标题（50字内）" />
        </el-form-item>
        <el-form-item label="描述" prop="description">
          <el-input v-model="form.description" type="textarea" :rows="4" maxlength="1000" show-word-limit placeholder="成色、入手渠道、瑕疵情况等" />
        </el-form-item>
        <el-form-item label="价格" prop="price">
          <el-input-number v-model="form.price" :min="0.01" :precision="2" :step="10" style="width: 200px" />
        </el-form-item>
        <el-form-item label="分类" prop="category">
          <el-select v-model="form.category" placeholder="选择分类" style="width: 200px">
            <el-option v-for="c in enumStore.categories" :key="c" :label="c" :value="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="成色" prop="condition">
          <el-select v-model="form.condition" placeholder="选择成色" style="width: 200px">
            <el-option v-for="c in enumStore.conditions" :key="c" :label="c" :value="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="交易方式" prop="trade_mode">
          <el-radio-group v-model="form.trade_mode">
            <el-radio value="escrow">担保交易（推荐）</el-radio>
            <el-radio value="offline">线下交易</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="图片" prop="images">
          <el-upload
            list-type="picture-card"
            :auto-upload="false"
            :limit="9"
            accept="image/jpeg,image/png,image/webp"
            :on-change="onFileChange"
            :on-remove="onRemove"
          >
            <el-icon><Plus /></el-icon>
          </el-upload>
        </el-form-item>
        <el-button type="primary" :loading="loading" @click="submit">提交审核</el-button>
      </el-form>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { productApi, fileApi, metaApi } from '../../api'
import { useEnumStore } from '../../stores/enums'

const router = useRouter()
const enumStore = useEnumStore()
const formRef = ref()
const loading = ref(false)
const filesCache = new Map()

const form = reactive({
  title: '', description: '', price: 0.01, category: '', condition: '', trade_mode: 'escrow', images: []
})

const rules = {
  title: [{ required: true, message: '请输入标题' }],
  description: [{ required: true, message: '请输入描述' }],
  price: [{ required: true, message: '请输入价格' }],
  category: [{ required: true, message: '请选择分类' }],
  condition: [{ required: true, message: '请选择成色' }],
  images: [{ required: true, type: 'array', min: 1, message: '请至少上传1张图片' }]
}

async function onFileChange(file) {
  if (!file.raw) return
  const res = await fileApi.upload(file.raw)
  filesCache.set(file.uid, res.file_key)
  form.images = [...filesCache.values()]
}

function onRemove(file) {
  filesCache.delete(file.uid)
  form.images = [...filesCache.values()]
}

async function submit() {
  await formRef.value.validate()
  loading.value = true
  try {
    const data = await productApi.create(form)
    ElMessage.success('提交成功，等待管理员审核')
    router.push('/')
  } catch (e) {
    if (e?.code === 'FORBIDDEN_ITEM') ElMessage.error(e.message || '发布内容被拦截')
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  if (!enumStore.enums) enumStore.setEnums(await metaApi.enums())
})
</script>