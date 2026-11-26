import { useCallback, useEffect, useRef, useState } from 'react'
import { Button, Input, Modal, Pagination, Popconfirm, Select, Space, Table, Tag } from 'antd'
import { listAdminUsers, listSchools, revokeCertification, setUserStatus } from '../../api/admin'
import type { components } from '../../api/types'
import { DegradedBanner } from '../../components/DegradedBanner'
import { PageHeader } from '../../components/PageHeader'
import { useQueryList } from '../../hooks/useQueryList'
import type { DegradedFields } from '../../types'
import { AUTH_STATUS_TEXT, USER_ACCOUNT_STATUS_TEXT } from '../../utils/statusText'

type User = components['schemas']['AdminUserItem']
const ROLE_TEXT: Record<User['role'], string> = { student: '学生', admin: '管理员' }

export function UserManagePage() {
  const [keyword, setKeyword] = useState('')
  const [search, setSearch] = useState('')
  const [school, setSchool] = useState<number>()
  const [auth, setAuth] = useState<User['auth_status']>()
  const [status, setStatus] = useState<User['status']>()
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const [message, setMessage] = useState('')
  const [degradation, setDegradation] = useState<DegradedFields | null>(null)
  const [revoke, setRevoke] = useState<User | null>(null)
  useEffect(() => { const timer = window.setTimeout(() => { setSearch(keyword); setPage(1) }, 300); return () => window.clearTimeout(timer) }, [keyword])
  const fetcher = useCallback(() => listAdminUsers({ keyword: search, school_id: school, auth_status: auth, status, page, page_size: 20 }), [search, school, auth, status, page])
  const { data, fetching, error, retry } = useQueryList(fetcher)
  const schools = useQueryList(listSchools)
  async function run(operation: () => Promise<DegradedFields>) {
    if (busyRef.current || fetching) return
    busyRef.current = true
    setBusy(true)
    setMessage('')
    setDegradation(null)
    try {
      const result = await operation()
      if (result.degraded) setDegradation(result)
      setRevoke(null)
      retry()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : '操作失败，请重试')
    } finally {
      busyRef.current = false
      setBusy(false)
    }
  }
  return <section>
    <PageHeader title="用户管理" description="查询用户、封禁及撤销认证" />
    <Space wrap>
      <label htmlFor="user-school">学校</label><Select id="user-school" allowClear placeholder="全部学校" value={school} onChange={v => { setSchool(v); setPage(1) }} options={schools.data?.map(s => ({ value: s.id, label: s.name }))} />
      <label htmlFor="user-auth">认证状态</label><Select id="user-auth" allowClear placeholder="全部认证状态" value={auth} onChange={v => { setAuth(v); setPage(1) }} options={Object.entries(AUTH_STATUS_TEXT).map(([value, label]) => ({ value, label }))} />
      <label htmlFor="user-status">账号状态</label><Select id="user-status" allowClear placeholder="全部账号状态" value={status} onChange={v => { setStatus(v); setPage(1) }} options={Object.entries(USER_ACCOUNT_STATUS_TEXT).map(([value, label]) => ({ value, label }))} />
      <label htmlFor="user-keyword">关键词</label><Input id="user-keyword" value={keyword} onChange={e => setKeyword(e.target.value)} placeholder="用户名、学号或展示名" maxLength={100} />
    </Space>
    {schools.error && <p role="alert">学校加载失败：{schools.error} <Button onClick={schools.retry}>重试</Button></p>}
    {(message || error) && <p role="alert">{message || error} {error && <Button onClick={retry}>重试</Button>}</p>}
    {degradation && <DegradedBanner reason={degradation.degraded_reason} fallback="用户状态已更新，部分关联服务暂不可用" />}
    <div className="admin-scroll-region admin-table-1200" role="region" aria-label="用户表格，可纵向与横向滚动" tabIndex={0} aria-busy={fetching || busy}>
      <Table<User> rowKey="id" loading={fetching} dataSource={error || fetching ? [] : data?.items ?? []} pagination={false} locale={{ emptyText: fetching || error ? null : <span role="status">没有符合条件的用户，可调整筛选条件</span> }} columns={[
        { title: '展示名', dataIndex: 'display_name' }, { title: '用户名', dataIndex: 'username' }, { title: '学号', dataIndex: 'student_no' },
        { title: '学校', render: (_, row) => row.school?.name ?? '—' }, { title: '角色', render: (_, row) => ROLE_TEXT[row.role] }, { title: '认证状态', render: (_, row) => <Tag>{AUTH_STATUS_TEXT[row.auth_status]}</Tag> },
        { title: '账号状态', render: (_, row) => USER_ACCOUNT_STATUS_TEXT[row.status] }, { title: '商品数', dataIndex: 'product_count' }, { title: '订单数', dataIndex: 'order_count' }, { title: '注册时间', dataIndex: 'created_at' },
        { title: '操作', render: (_, row) => <Space wrap><Popconfirm title={row.status === 'active' ? '封禁后其所有登录立即失效；解封后需重新登录' : '确认解封？解封后需重新登录'} onConfirm={() => run(() => setUserStatus(row.id, { action: row.status === 'active' ? 'ban' : 'unban' }))}><Button disabled={busy}>{row.status === 'active' ? '封禁' : '解封'}</Button></Popconfirm>{row.role === 'student' && <Button disabled={busy} onClick={() => setRevoke(row)}>撤销认证</Button>}</Space> },
      ]} />
    </div>
    <nav className="admin-pagination" aria-label="用户列表分页">
      <Pagination current={page} pageSize={20} total={data?.total ?? 0} onChange={setPage} showSizeChanger={false} />
    </nav>
    <Modal title="撤销认证" open={revoke !== null} confirmLoading={busy} onCancel={() => !busy && setRevoke(null)} onOk={() => { if (revoke) void run(() => revokeCertification(revoke.id)) }} okText="确认撤销" cancelText="取消"><p>其名下在售商品将全部下架。确认撤销 {revoke?.display_name} 的认证？</p>{message && <p role="alert">{message}</p>}</Modal>
  </section>
}
