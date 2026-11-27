import { createRouter, createWebHistory } from 'vue-router'
import { useUserStore } from '../stores/user'

const routes = [
  { path: '/', name: 'home', component: () => import('../views/home/HomeView.vue') },
  { path: '/login', name: 'login', component: () => import('../views/auth/LoginView.vue') },
  { path: '/register', name: 'register', component: () => import('../views/auth/RegisterView.vue') },
  { path: '/certify', name: 'certify', component: () => import('../views/auth/CertifyView.vue'), meta: { requiresAuth: true } },
  { path: '/products/:id', name: 'product-detail', component: () => import('../views/product/ProductDetailView.vue') },
  { path: '/publish', name: 'product-publish', component: () => import('../views/product/ProductPublishView.vue'), meta: { requiresAuth: true, requiresCert: true } },
  { path: '/favorites', name: 'favorites', component: () => import('../views/favorite/FavoritesView.vue'), meta: { requiresAuth: true } },
  { path: '/chat', name: 'chat', component: () => import('../views/chat/ChatView.vue'), meta: { requiresAuth: true } },
  { path: '/orders', name: 'orders', component: () => import('../views/order/OrdersView.vue'), meta: { requiresAuth: true } },
  { path: '/orders/:orderNo', name: 'order-detail', component: () => import('../views/order/OrderDetailView.vue'), meta: { requiresAuth: true } },
  { path: '/credit', name: 'credit', component: () => import('../views/credit/CreditView.vue'), meta: { requiresAuth: true } },
  { path: '/wantbuys', name: 'wantbuys', component: () => import('../views/wantbuy/WantBuyListView.vue') },
  { path: '/wantbuys/publish', name: 'wantbuy-publish', component: () => import('../views/wantbuy/WantBuyPublishView.vue'), meta: { requiresAuth: true, requiresCert: true } },
  { path: '/wantbuys/:id', name: 'wantbuy-detail', component: () => import('../views/wantbuy/WantBuyDetailView.vue') },
  { path: '/notifications', name: 'notifications', component: () => import('../views/notification/NotificationView.vue'), meta: { requiresAuth: true } },
  { path: '/user/:id', name: 'user-profile', component: () => import('../views/user/UserProfileView.vue') },
  { path: '/profile', name: 'profile', component: () => import('../views/user/ProfileView.vue'), meta: { requiresAuth: true } },
  {
    path: '/admin',
    component: () => import('../admin/AdminLayout.vue'),
    meta: { requiresAuth: true, requiresAdmin: true },
    children: [
      { path: '', redirect: '/admin/products' },
      { path: 'products', name: 'admin-products', component: () => import('../admin/views/AdminProducts.vue') },
      { path: 'users', name: 'admin-users', component: () => import('../admin/views/AdminUsers.vue') },
      { path: 'disputes', name: 'admin-disputes', component: () => import('../admin/views/AdminDisputes.vue') },
      { path: 'stats', name: 'admin-stats', component: () => import('../admin/views/AdminStats.vue') },
      { path: 'audit', name: 'admin-audit', component: () => import('../admin/views/AdminAudit.vue') }
    ]
  },
  { path: '/:pathMatch(.*)*', redirect: '/' }
]

const router = createRouter({
  history: createWebHistory(),
  routes
})

router.beforeEach((to) => {
  const userStore = useUserStore()
  if (to.meta.requiresAuth && !userStore.isLoggedIn) {
    return { name: 'login' }
  }
  if (to.meta.requiresCert && !userStore.isCertified) {
    return { name: 'certify' }
  }
  if (to.meta.requiresAdmin && !userStore.isAdmin) {
    return { name: 'home' }
  }
})

export default router