import { createBrowserRouter } from 'react-router-dom'
import { AdminLayout } from '../layouts/AdminLayout'
import { UserLayout } from '../layouts/UserLayout'
import { GuestOnly, RequireAdmin, RequireAuth, RequireStudent, RequireVerified } from './guards'
import {
  AdminDashboardPage,
  CertificationQueuePage,
  UserManagePage,
  ProductDisposePage,
  SchoolManagePage,
  CategoryManagePage,
  StatsPage,
  AdminLogPage,
  CertificationPage,
  ChatWindowPage,
  ConversationListPage,
  ForgotPasswordPage,
  HomePage,
  LoginPage,
  NotFoundPage,
  OrderCheckoutPage,
  OrderDetailPage,
  OrderListPage,
  OrderPayPage,
  OrderReviewPage,
  ProductDetailPage,
  ProductListPage,
  MyFavoritesPage,
  MyProductsPage,
  ProductPublishPage,
  ProfilePage,
  UserProfilePage,
  RegisterPage,
  SearchPage,
} from './lazyPages'

/**
 * 路由表：
 * - 游客专属 auth 三页（GuestOnly）；需登录（RequireAuth）：/certification、/profile
 * - 商品域浏览面（RequireVerified）：首页推荐（AC-02 准入线）
 * - 商品域学生面（RequireStudent，后续步骤增量接入）
 * - 需管理员（RequireAdmin）：/admin
 * 页面入口另有二次守卫（见各页面），路由 + 页面双层拦截。
 */
export const router = createBrowserRouter([
  {
    path: '/',
    element: <UserLayout />,
    children: [
      {
        element: <RequireVerified />,
        children: [
          { index: true, element: <HomePage /> },
          { path: 'products', element: <ProductListPage /> },
          { path: 'products/:id', element: <ProductDetailPage /> },
          { path: 'search', element: <SearchPage /> },
        ],
      },
      {
        element: <RequireStudent />,
        children: [
          { path: 'publish', element: <ProductPublishPage /> },
          { path: 'products/:id/edit', element: <ProductPublishPage /> },
          { path: 'my/products', element: <MyProductsPage /> },
          { path: 'my/favorites', element: <MyFavoritesPage /> },
          // 交易域（b3）：管理员无交易能力，与发布/我的商品同级守卫
          { path: 'orders/checkout', element: <OrderCheckoutPage /> },
          { path: 'orders/:id/pay', element: <OrderPayPage /> },
          { path: 'orders/:id/review', element: <OrderReviewPage /> },
          { path: 'orders/:id', element: <OrderDetailPage /> },
          { path: 'orders', element: <OrderListPage /> },
          // 聊天域（b4）：管理员无聊天能力，与订单同级守卫（权限矩阵「实时聊天 ❌ 管理员」）
          { path: 'chat', element: <ConversationListPage /> },
          { path: 'chat/:id', element: <ChatWindowPage /> },
        ],
      },
      {
        element: <GuestOnly />,
        children: [
          { path: 'login', element: <LoginPage /> },
          { path: 'register', element: <RegisterPage /> },
          { path: 'forgot-password', element: <ForgotPasswordPage /> },
        ],
      },
      {
        element: <RequireAuth />,
        children: [
          { path: 'certification', element: <CertificationPage /> },
          { path: 'profile', element: <ProfilePage /> },
        ],
      },
      {
        // 用户主页（b3）：verified 学生与管理员均可查看（非本校 404/9002 防探测）
        element: <RequireVerified />,
        children: [{ path: 'users/:id', element: <UserProfilePage /> }],
      },
      { path: '*', element: <NotFoundPage /> },
    ],
  },
  {
    path: '/admin',
    element: <RequireAdmin />,
    children: [
      {
        element: <AdminLayout />,
        children: [
          { index: true, element: <AdminDashboardPage /> },
          { path: 'certifications', element: <CertificationQueuePage /> },
          { path: 'users', element: <UserManagePage /> },
          { path: 'products', element: <ProductDisposePage /> },
          { path: 'schools', element: <SchoolManagePage /> },
          { path: 'categories', element: <CategoryManagePage /> },
          { path: 'stats', element: <StatsPage /> },
          { path: 'logs', element: <AdminLogPage /> },
        ],
      },
    ],
  },
])
