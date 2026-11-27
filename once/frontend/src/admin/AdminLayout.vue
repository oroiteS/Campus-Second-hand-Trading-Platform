<template>
  <div class="admin-layout">
    <aside class="sidebar">
      <div class="brand">拾光集市 · 管理后台</div>
      <el-menu :default-active="$route.path" router background-color="#001529" text-color="#rgba(255,255,255,0.68)" active-text-color="#fff">
        <el-menu-item index="/admin/products"><el-icon><Goods /></el-icon>商品审核</el-menu-item>
        <el-menu-item index="/admin/users"><el-icon><User /></el-icon>用户管理</el-menu-item>
        <el-menu-item index="/admin/disputes"><el-icon><WarnTriangleFilled /></el-icon>纠纷仲裁</el-menu-item>
        <el-menu-item index="/admin/stats"><el-icon><DataAnalysis /></el-icon>运营统计</el-menu-item>
        <el-menu-item index="/admin/audit"><el-icon><Document /></el-icon>审计日志</el-menu-item>
      </el-menu>
      <div style="position: absolute; bottom: 16px; left: 16px">
        <el-button size="small" @click="$router.push('/')">返回前台</el-button>
      </div>
    </aside>
    <main class="content">
      <router-view />
    </main>
  </div>
</template>

<script setup>
</script>

<style scoped>
.admin-layout { display: flex; min-height: 100vh; }
.sidebar { width: 200px; background: #001529; position: relative; }
.brand { color: #fff; font-size: 15px; font-weight: 700; padding: 18px 16px; border-bottom: 1px solid rgba(255,255,255,0.1); }
.sidebar :deep(.el-menu) { border-right: none; }
.sidebar :deep(.el-menu-item) { color: rgba(255,255,255,0.68); }
.sidebar :deep(.el-menu-item.is-active) { background: #409eff; color: #fff; }
.content { flex: 1; padding: 24px; background: #f5f7fa; }
</style>