import { Card } from 'antd'
import { Link } from 'react-router-dom'
import { PageHeader } from '../../components/PageHeader'
import { useAuthStore } from '../../stores/authStore'

const entries = [
  ['certifications', '认证审核', '处理校园认证申请'],
  ['users', '用户管理', '查看用户与账号状态'],
  ['products', '商品处置', '处理商品与待复核队列'],
  ['schools', '学校管理', '维护学校、校区和导入'],
  ['categories', '分类管理', '维护商品分类'],
  ['stats', '数据统计', '查看平台指标与趋势'],
  ['logs', '操作日志', '查看管理操作记录'],
] as const

export function AdminDashboardPage() {
  const user = useAuthStore((s) => s.user)
  return <section>
    <PageHeader title="管理后台概览" description={`欢迎，${user?.display_name ?? '管理员'}（管理员不具备发布与交易能力）`} />
    <div className="admin-page-grid">{entries.map(([path, title, description]) => <Card key={path} title={<Link to={`/admin/${path}`}>{title}</Link>}>{description}</Card>)}</div>
  </section>
}
