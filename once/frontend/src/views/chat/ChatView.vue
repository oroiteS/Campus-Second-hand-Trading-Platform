<template>
  <div class="chat-page">
    <div class="conv-list">
      <el-input v-model="keyword" placeholder="搜索会话" prefix-icon="Search" style="margin-bottom: 10px" />
      <div v-for="c in filteredConvs" :key="c.id" class="conv-item" :class="{ active: c.id === activeId }" @click="openConv(c)">
        <el-badge :value="c.unread_count" :hidden="!c.unread_count">
          <el-avatar :size="40" :src="c.peer?.avatar">{{ c.peer?.nickname?.[0] }}</el-avatar>
        </el-badge>
        <div style="margin-left: 10px; overflow: hidden">
          <div style="font-weight: 600">{{ c.peer?.nickname }}</div>
          <div class="text-muted" style="overflow: hidden; text-overflow: ellipsis; white-space: nowrap">
            {{ c.last_message?.content_summary || '暂无消息' }}
          </div>
        </div>
      </div>
      <el-empty v-if="!filteredConvs.length" description="暂无会话" :image-size="60" />
    </div>
    <div class="chat-body">
      <template v-if="activeId">
        <div class="msg-list" ref="msgList">
          <div v-for="m in messages" :key="m.id" class="msg-row" :class="{ mine: m.sender_id === userStore.user?.id }">
            <div class="bubble">{{ m.content }}</div>
            <div class="text-muted">{{ shortTime(m.sent_at) }}</div>
          </div>
        </div>
        <div class="input-bar">
          <el-input v-model="draft" type="textarea" :rows="2" placeholder="输入消息..." @keyup.enter.prevent="send" />
          <el-button type="primary" @click="send">发送</el-button>
        </div>
      </template>
      <el-empty v-else description="选择一个会话开始聊天" />
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { conversationApi } from '../../api'
import { useUserStore } from '../../stores/user'
import { useChatStore } from '../../stores/chat'
import { getChatSocket } from '../../api/socket'

const route = useRoute()
const userStore = useUserStore()
const chatStore = useChatStore()
const keyword = ref('')
const activeId = ref(null)
const messages = ref([])
const draft = ref('')
const msgList = ref()
const socket = getChatSocket()

const filteredConvs = computed(() => {
  const kw = keyword.value
  if (!kw) return chatStore.conversations
  return chatStore.conversations.filter(c => c.peer?.nickname?.includes(kw))
})

function shortTime(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit' })
}

async function openConv(c) {
  activeId.value = c.id
  chatStore.setActive(c.id)
  const data = await conversationApi.messages(c.id, { limit: 50 })
  messages.value = data.items
  c.unread_count = 0
  chatStore.unreadTotal = chatStore.conversations.reduce((s, x) => s + (x.unread_count || 0), 0)
  socket.emit('join', { conversation_id: c.id })
  await nextTick()
  if (msgList.value) msgList.value.scrollTop = msgList.value.scrollHeight
}

async function send() {
  if (!draft.value.trim()) return
  try {
    await conversationApi.send(activeId.value, draft.value)
    draft.value = ''
    const data = await conversationApi.messages(activeId.value, { limit: 50 })
    messages.value = data.items
    await nextTick()
    if (msgList.value) msgList.value.scrollTop = msgList.value.scrollHeight
  } catch (e) { /* message already shown */ }
}

const onMessageNew = (payload) => {
  if (!payload?.message) return
  if (String(payload.conversation_id) !== String(activeId.value)) return
  if (messages.value.some(m => m.id === payload.message.id)) return
  messages.value.push(payload.message)
  nextTick(() => { if (msgList.value) msgList.value.scrollTop = msgList.value.scrollHeight })
}

const onConnect = () => {
  if (activeId.value) socket.emit('join', { conversation_id: activeId.value })
}

onMounted(async () => {
  const data = await conversationApi.list()
  chatStore.setConversations(data.items)
  socket.on('message:new', onMessageNew)
  socket.on('connect', onConnect)
  const convQuery = route.query.conv
  if (convQuery) {
    const found = chatStore.conversations.find(c => String(c.id) === String(convQuery))
    if (found) openConv(found)
  }
})

onUnmounted(() => {
  socket.off('message:new', onMessageNew)
  socket.off('connect', onConnect)
})
</script>

<style scoped>
.chat-page { display: flex; gap: 16px; height: calc(100vh - 140px); }
.conv-list { width: 280px; background: #fff; border-radius: 8px; padding: 12px; overflow-y: auto; }
.conv-item { display: flex; align-items: center; padding: 10px; border-radius: 6px; cursor: pointer; }
.conv-item:hover { background: #f5f7fa; }
.conv-item.active { background: #ecf5ff; }
.chat-body { flex: 1; background: #fff; border-radius: 8px; display: flex; flex-direction: column; }
.msg-list { flex: 1; overflow-y: auto; padding: 16px; }
.msg-row { margin-bottom: 12px; display: flex; flex-direction: column; }
.msg-row.mine { align-items: flex-end; }
.bubble { max-width: 60%; background: #f0f2f5; padding: 8px 12px; border-radius: 8px; }
.mine .bubble { background: #409eff; color: #fff; }
.input-bar { display: flex; gap: 10px; padding: 12px; border-top: 1px solid #ebeef5; }
</style>