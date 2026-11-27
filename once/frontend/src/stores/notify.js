import { defineStore } from 'pinia'

export const useNotificationStore = defineStore('notification', {
  state: () => ({
    unreadCount: 0
  }),
  actions: {
    setUnread(n) { this.unreadCount = n },
    incr() { this.unreadCount++ }
  }
})