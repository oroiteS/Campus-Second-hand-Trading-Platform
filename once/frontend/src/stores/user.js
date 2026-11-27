import { defineStore } from 'pinia'

export const useUserStore = defineStore('user', {
  state: () => ({
    accessToken: localStorage.getItem('access_token') || '',
    refreshToken: localStorage.getItem('refresh_token') || '',
    user: null
  }),
  getters: {
    isLoggedIn: s => !!s.accessToken,
    isAdmin: s => s.user?.role === 'admin',
    isCertified: s => s.user?.cert_status === '已认证'
  },
  actions: {
    setTokens(access, refresh) {
      this.accessToken = access
      this.refreshToken = refresh
      localStorage.setItem('access_token', access)
      localStorage.setItem('refresh_token', refresh)
    },
    setUser(user) {
      this.user = user
    },
    updateUser(patch) {
      this.user = { ...this.user, ...patch }
    },
    logout() {
      this.accessToken = ''
      this.refreshToken = ''
      this.user = null
      localStorage.removeItem('access_token')
      localStorage.removeItem('refresh_token')
    }
  },
  persist: true
})