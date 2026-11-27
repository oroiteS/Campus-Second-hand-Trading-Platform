import { defineStore } from 'pinia'

export const useEnumStore = defineStore('enums', {
  state: () => ({
    enums: null
  }),
  getters: {
    categories: s => s.enums?.categories || [],
    conditions: s => s.enums?.conditions || [],
    tradeModes: s => s.enums?.trade_modes || [],
    productStatus: s => s.enums?.product_status || [],
    orderStatus: s => s.enums?.order_status || [],
    escrowStatus: s => s.enums?.escrow_status || [],
    creditLevels: s => s.enums?.credit_levels || []
  },
  actions: {
    setEnums(data) { this.enums = data }
  },
  persist: true
})