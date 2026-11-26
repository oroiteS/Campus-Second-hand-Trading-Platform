import { useCallback, useState } from 'react'
import { Button, InputNumber, Pagination, Select, Table, Tag, Tooltip } from 'antd'
import { listAdminLogs } from '../../api/admin'
import type { components } from '../../api/types'
import { PageHeader } from '../../components/PageHeader'
import { useQueryList } from '../../hooks/useQueryList'
import { ADMIN_LOG_ACTION_TEXT, ADMIN_LOG_TARGET_TEXT } from '../../utils/statusText'

type Log = components['schemas']['AdminLogItem']

export function AdminLogPage() {
  const [target, setTarget] = useState<Log['target_type']>()
  const [operator, setOperator] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const fetcher = useCallback(() => listAdminLogs({ target_type: target, operator_id: operator ?? undefined, page, page_size: 20 }), [target, operator, page])
  const { data, fetching, error, retry } = useQueryList(fetcher)
  return <section aria-busy={fetching}>
    <PageHeader title="操作日志" description="查看管理操作记录" />
    <div>
      <label htmlFor="log-target">对象类型</label>{' '}
      <Select id="log-target" allowClear placeholder="全部类型" value={target} onChange={value => { setTarget(value); setPage(1) }} options={Object.entries(ADMIN_LOG_TARGET_TEXT).map(([value, label]) => ({ value, label }))} />{' '}
      <label htmlFor="log-operator">操作人 ID</label>{' '}
      <InputNumber id="log-operator" min={1} precision={0} value={operator} onChange={value => { setOperator(value); setPage(1) }} />
    </div>
    {error && <div role="alert">{error} <Button onClick={retry}>重试</Button></div>}
    <div className="admin-scroll-region admin-table-800" role="region" aria-label="操作日志表格，可纵向与横向滚动" tabIndex={0}>
      <Table<Log> rowKey="id" loading={fetching} dataSource={error || fetching ? [] : data?.items ?? []} locale={{ emptyText: fetching || error ? null : <span role="status">暂无操作日志，可调整筛选条件</span> }} pagination={false} columns={[
        { title: '时间', dataIndex: 'created_at' },
        { title: '操作人', render: (_, row) => row.operator.display_name },
        { title: '对象类型', render: (_, row) => <Tag>{ADMIN_LOG_TARGET_TEXT[row.target_type]}</Tag> },
        { title: '对象', dataIndex: 'target_label' },
        { title: '动作', render: (_, row) => ADMIN_LOG_ACTION_TEXT[row.action] },
        { title: '原因', render: (_, row) => row.reason ? <Tooltip title={row.reason}>{row.reason}</Tooltip> : '—' },
      ]} />
    </div>
    <nav className="admin-pagination" aria-label="操作日志分页">
      <Pagination current={page} pageSize={20} total={data?.total ?? 0} onChange={setPage} showSizeChanger={false} />
    </nav>
  </section>
}
