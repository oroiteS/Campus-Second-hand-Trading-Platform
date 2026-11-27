<template>
  <div class="layout">
    <header class="header">
      <div class="logo" @click="$router.push('/')">
        <el-icon style="font-size: 26px"><Sunny /></el-icon>
        <span>拾光集市</span>
      </div>
      <nav class="nav">
        <router-link to="/">集市</router-link>
        <router-link to="/wantbuys">求购专区</router-link>
        <template v-if="userStore.isLoggedIn">
          <router-link to="/publish"><el-button type="primary" size="small">发布闲置</el-button></router-link>
        </template>
      </nav>
      <div class="actions">
        <template v-if="userStore.isLoggedIn">
          <el-badge :value="chatStore.unreadTotal" :hidden="!chatStore.unreadTotal">
            <el-button circle @click="$router.push('/chat')"><el-icon><ChatDotRound /></el-icon></el-button>
          </el-badge>
          <el-badge :value="notifyStore.unreadCount" :hidden="!notifyStore.unreadCount">
            <el-button circle @click="$router.push('/notifications')"><el-icon><Bell /></el-icon></el-button>
          </el-badge>
          <el-dropdown @command="onCommand">
            <span class="user-info">
              <el-avatar :size="28" :src="userStore.user?.avatar" />
              <span>{{ userStore.user?.nickname }}</span>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">个人中心</el-dropdown-item>
                <el-dropdown-item command="orders">我的订单</el-dropdown-item>
                <el-dropdown-item command="favorites">我的收藏</el-dropdown-item>
                <el-dropdown-item command="credit">我的信用</el-dropdown-item>
                <el-dropdown-item v-if="userStore.isAdmin" command="admin">管理后台</el-dropdown-item>
                <el-dropdown-item divided command="logout">退出登录</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </template>
        <template v-else>
          <el-button link @click="$router.push('/login')">登录</el-button>
          <el-button type="primary" @click="$router.push('/register')">注册</el-button>
        </template>
      </div>
    </header>
    <main class="main">
      <router-view />
    </main>
  </div>
</template>

<script setup>
import { onUnmounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '../stores/user'
import { useChatStore } from '../stores/chat'
import { useNotificationStore } from '../stores/notify'
import { conversationApi, notificationApi } from '../api'
import { getNotifySocket, resetSockets } from '../api/socket'

const router = useRouter()
const userStore = useUserStore()
const chatStore = useChatStore()
const notifyStore = useNotificationStore()

let notifySocket = null

async function onUnreadUpdate(data) {
  if (data?.unread_count !== undefined) {
    notifyStore.setUnread(data.unread_count)
  }
  if (data?.conversation_id !== undefined && userStore.isLoggedIn) {
    try {
      const convs = await conversationApi.list()
      chatStore.setConversations(convs.items)
    } catch (e) { /* ignore */ }
  }
}

function connectNotify() {
  if (notifySocket) {
    notifySocket.off('unread:update', onUnreadUpdate)
  }
  notifySocket = getNotifySocket()
  notifySocket.on('unread:update', onUnreadUpdate)
}

async function initUserSession() {
  if (!userStore.isLoggedIn) return
  try {
    const convs = await conversationApi.list()
    chatStore.setConversations(convs.items)
    const notif = await notificationApi.list({ page: 1, size: 1 })
    notifyStore.setUnread(notif.unread_count)
    connectNotify()
  } catch (e) { /* ignore */ }
}

watch(() => userStore.isLoggedIn, (loggedIn) => {
  if (loggedIn) {
    initUserSession()
  } else if (notifySocket) {
    notifySocket.off('unread:update', onUnreadUpdate)
    notifySocket = null
  }
}, { immediate: true })

onUnmounted(() => {
  if (notifySocket) {
    notifySocket.off('unread:update', onUnreadUpdate)
    notifySocket = null
  }
})

function onCommand(cmd) {
  if (cmd === 'logout') {
    userStore.logout()
    chatStore.reset()
    resetSockets()
    router.push('/')
    return
  }
  router.push({ name: cmd })
}
</script>

<style scoped>
.layout { min-height: 100vh; display: flex; flex-direction: column; }
.header { background: #fff; display: flex; align-items: center; padding: 0 24px; height: 60px; border-bottom: 1px solid #ebeef5; position: sticky; top: 0; z-index: 100; }
.logo { display: flex; align-items: center; gap: 8px; font-weight: 700; font-size: 20px; color: #409eff; cursor: pointer; margin-right: 32px; }
.nav { display: flex; align-items: center; gap: 24px; flex: 1; }
.nav a { color: #606266; }
.nav a.router-link-active { color: #409eff; }
.actions { display: flex; align-items: center; gap: 12px; }
.user-info { display: flex; align-items: center; gap: 8px; cursor: pointer; color: #606266; }
.main { flex: 1; padding: 20px; max-width: 1200px; width: 100%; margin: 0 auto; }
</style>