import { lazy } from 'react'

// 路由级代码分割（React.lazy，Suspense fallback 见各布局）
// 本文件只导出 lazy 组件，保持 fast refresh 合规
export const HomePage = lazy(() =>
  import('../pages/home/HomePage').then((m) => ({ default: m.HomePage })),
)
export const LoginPage = lazy(() =>
  import('../pages/auth/LoginPage').then((m) => ({ default: m.LoginPage })),
)
export const RegisterPage = lazy(() =>
  import('../pages/auth/RegisterPage').then((m) => ({ default: m.RegisterPage })),
)
export const ForgotPasswordPage = lazy(() =>
  import('../pages/auth/ForgotPasswordPage').then((m) => ({ default: m.ForgotPasswordPage })),
)
export const CertificationPage = lazy(() =>
  import('../pages/account/CertificationPage').then((m) => ({ default: m.CertificationPage })),
)
export const ProfilePage = lazy(() =>
  import('../pages/account/ProfilePage').then((m) => ({ default: m.ProfilePage })),
)
export const AdminDashboardPage = lazy(() =>
  import('../pages/admin/AdminDashboardPage').then((m) => ({ default: m.AdminDashboardPage })),
)
export const CertificationQueuePage = lazy(() => import('../pages/admin/CertificationQueuePage').then((m) => ({ default: m.CertificationQueuePage })))
export const UserManagePage = lazy(() => import('../pages/admin/UserManagePage').then((m) => ({ default: m.UserManagePage })))
export const ProductDisposePage = lazy(() => import('../pages/admin/ProductDisposePage').then((m) => ({ default: m.ProductDisposePage })))
export const SchoolManagePage = lazy(() => import('../pages/admin/SchoolManagePage').then((m) => ({ default: m.SchoolManagePage })))
export const CategoryManagePage = lazy(() => import('../pages/admin/CategoryManagePage').then((m) => ({ default: m.CategoryManagePage })))
export const StatsPage = lazy(() => import('../pages/admin/StatsPage').then((m) => ({ default: m.StatsPage })))
export const AdminLogPage = lazy(() => import('../pages/admin/AdminLogPage').then((m) => ({ default: m.AdminLogPage })))
export const ProductListPage = lazy(() =>
  import('../pages/product/ProductListPage').then((m) => ({ default: m.ProductListPage })),
)
export const ProductDetailPage = lazy(() =>
  import('../pages/product/ProductDetailPage').then((m) => ({ default: m.ProductDetailPage })),
)
export const ProductPublishPage = lazy(() =>
  import('../pages/product/ProductPublishPage').then((m) => ({ default: m.ProductPublishPage })),
)
export const MyProductsPage = lazy(() =>
  import('../pages/product/MyProductsPage').then((m) => ({ default: m.MyProductsPage })),
)
export const MyFavoritesPage = lazy(() =>
  import('../pages/product/MyFavoritesPage').then((m) => ({ default: m.MyFavoritesPage })),
)
export const SearchPage = lazy(() =>
  import('../pages/product/SearchPage').then((m) => ({ default: m.SearchPage })),
)
export const OrderCheckoutPage = lazy(() =>
  import('../pages/order/OrderCheckoutPage').then((m) => ({ default: m.OrderCheckoutPage })),
)
export const OrderListPage = lazy(() =>
  import('../pages/order/OrderListPage').then((m) => ({ default: m.OrderListPage })),
)
export const OrderDetailPage = lazy(() =>
  import('../pages/order/OrderDetailPage').then((m) => ({ default: m.OrderDetailPage })),
)
export const OrderPayPage = lazy(() =>
  import('../pages/order/OrderPayPage').then((m) => ({ default: m.OrderPayPage })),
)
export const OrderReviewPage = lazy(() =>
  import('../pages/order/OrderReviewPage').then((m) => ({ default: m.OrderReviewPage })),
)
export const UserProfilePage = lazy(() =>
  import('../pages/user/UserProfilePage').then((m) => ({ default: m.UserProfilePage })),
)
export const ConversationListPage = lazy(() =>
  import('../pages/chat/ConversationListPage').then((m) => ({
    default: m.ConversationListPage,
  })),
)
export const ChatWindowPage = lazy(() =>
  import('../pages/chat/ChatWindowPage').then((m) => ({ default: m.ChatWindowPage })),
)
export const NotFoundPage = lazy(() =>
  import('../pages/NotFoundPage').then((m) => ({ default: m.NotFoundPage })),
)
