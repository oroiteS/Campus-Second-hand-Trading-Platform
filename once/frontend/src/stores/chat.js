import { defineStore } from 'pinia'

export const useChatStore = defineStore('chat', {
  state: () => ({
    conversations: [],
    unreadTotal: 0,
    activeConvId: null,
    messages: []
  }),
  actions: {
    setConversations(list) {
      this.conversations = list
      this.unreadTotal = list.reduce((sum, c) => sum + (c.unread_count || 0), 0)
    },
    setActive(convId) {
      this.activeConvId = convId
      this.messages = []
    },
    pushMessage(convId, message) {
      if (this.activeConvId === convId) {
        this.messages.push(message)
      }
      const conv = this.conversations.find(c => c.id === convId)
      if (conv) {
        conv.last_message = { content_summary: message.content, sender_id: message.sender_id }
        if (this.activeConvId !== convId) conv.unread_count++ 
      }
      this.unreadTotal = this.conversations.reduce((sum, c) => sum + (c.unread_count || 0), 0)
    },
    reset() {
      this.conversations = []
      this.unreadTotal = 0
      this.activeConvId = null
      this.messages = []
    }
  }
})