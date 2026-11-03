import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Button, Input, Modal, Popconfirm, Select, Space, Table, Tabs, Tag, Tooltip } from 'antd'
import { deleteAdminProduct, listAdminProducts, listSchools, takedownProduct } from '../../api/admin'
import type { components, operations } from '../../api/types'
import { PageHeader } from '../../components/PageHeader'
import { useQueryList } from '../../hooks/useQueryList'
import { usePrivacyReadAllowed } from '../../stores/authStore'
import { CONDITION_TEXT, MODERATION_STATUS_TEXT, PRODUCT_STATUS_TEXT } from '../../utils/statusText'

type Item = components['schemas']['AdminProductItem']
type Query = NonNullable<operations['listAdminProducts']['parameters']['query']>

export function ProductDisposePage() {
  const privacyReadAllowed = usePrivacyReadAllowed()
  const [keyword, setKeyword] = useState('')
  const [search, setSearch] = useState('')
  const [school, setSchool] = useState<number>()
  const [status, setStatus] = useState<Query['status']>()
  const [moderation, setModeration] = useState<Query['moderation_status']>()
  const [page, setPage] = useState(1)
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const tableContainer = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const scroll = tableContainer.current?.querySelector<HTMLElement>('.ant-table-content')
    if (scroll) {
      scroll.tabIndex = 0
      scroll.setAttribute('role', 'region')
      scroll.setAttribute('aria-label', '商品表格，可横向滚动')
    }
  })
  const [message, setMessage] = useState('')
  const [notice, setNotice] = useState('')
  const [dialog, setDialog] = useState<{ item: Item; action: 'force_off' | 'delete' } | null>(null)
  const [reason, setReason] = useState('')
  useEffect(() => { const timer = window.setTimeout(() => { setSearch(keyword); setPage(1) }, 300); return () => window.clearTimeout(timer) }, [keyword])
  const fetcher = useCallback(() => listAdminProducts({ keyword: search, school_id: school, status, moderation_status: moderation, page, page_size: 20 }), [search, school, status, moderation, page])
  const { data, fetching, error, retry } = useQueryList(fetcher)
  const schools = useQueryList(listSchools)
  async function run(operation: () => Promise<Item | components['schemas']['AdminDeletedResult']>, restore = false) {
    if (busyRef.current || fetching) return
    busyRef.current = true
    setBusy(true); setMessage(''); setNotice('')
    try {
      const result = await operation()
      if (restore && 'status' in result) setNotice(result.status === 'trading' ? '交易恢复' : result.status === 'off_sale' ? '卖家未认证或不属商品学校，暂不可上架' : '已恢复上架')
      setDialog(null); setReason(''); retry()
    } catch (err) { setMessage(err instanceof Error ? err.message : '操作失败，请重试'); retry() } finally { busyRef.current = false; setBusy(false) }
  }
  function submit() {
    if (!dialog) return
    if (!reason.trim() || Array.from(reason).length > 200) { setMessage('请填写 1–200 字的原因'); return }
    void run(() => dialog.action === 'delete' ? deleteAdminProduct(dialog.item.id, { reason }) : takedownProduct(dialog.item.id, { action: 'force_off', reason }))
  }
  return <section aria-busy={fetching || busy}>
    <PageHeader title="商品处置" description="查看商品和敏感词复核状态" />
    <Tabs aria-label="商品队列" activeKey={moderation === 'pending_review' ? 'pending' : 'all'} onChange={key => { setModeration(key === 'pending' ? 'pending_review' : undefined); setPage(1) }} items={[{ key: 'all', label: '全部商品' }, { key: 'pending', label: '待复核' }]} />
    <Space wrap>
      <label htmlFor="product-school">学校</label><Select id="product-school" allowClear placeholder="全部学校" value={school} onChange={v => { setSchool(v); setPage(1) }} options={schools.data?.map(s => ({ value: s.id, label: s.name }))} />
      <label htmlFor="product-status">商品状态</label><Select id="product-status" allowClear placeholder="全部状态" value={status} onChange={v => { setStatus(v); setPage(1) }} options={Object.entries(PRODUCT_STATUS_TEXT).filter(([value]) => value !== 'deleted').map(([value, label]) => ({ value, label }))} />
      <label htmlFor="product-moderation">复核状态</label><Select id="product-moderation" allowClear placeholder="全部复核状态" value={moderation} onChange={v => { setModeration(v); setPage(1) }} options={Object.entries(MODERATION_STATUS_TEXT).map(([value, label]) => ({ value, label }))} />
      <label htmlFor="product-keyword">关键词</label><Input id="product-keyword" value={keyword} onChange={e => setKeyword(e.target.value)} maxLength={100} />
    </Space>
    {schools.error && <p role="alert">学校加载失败：{schools.error} <Button onClick={schools.retry}>重试</Button></p>}
    {(message || error) && <p role="alert">{message || error} {error && <Button onClick={retry}>重试</Button>}</p>}{notice && <p role="status">{notice}</p>}
    {!privacyReadAllowed && <p role="alert">封面暂无法安全读取，请关闭此页面并使用无离线控制的新页面重试。</p>}
    <div ref={tableContainer}>
      <Table<Item> rowKey="id" loading={fetching} dataSource={error || fetching ? [] : data?.items ?? []} scroll={{ x: 1200 }} pagination={{ current: page, pageSize: 20, total: data?.total ?? 0, onChange: setPage, showSizeChanger: false }} columns={[
        { title: '封面', render: (_, row) => row.cover_image ? (privacyReadAllowed ? <img src={row.cover_image.url} alt={`${row.title}封面`} width={56} height={56} loading="lazy" decoding="async" /> : '封面不可安全读取') : '无封面' },
        { title: '标题', dataIndex: 'title' }, { title: '价格', render: (_, row) => `¥${row.price.toFixed(2)}` }, { title: '成色', render: (_, row) => CONDITION_TEXT[row.condition] },
        { title: '状态', render: (_, row) => PRODUCT_STATUS_TEXT[row.status] }, { title: '复核', render: (_, row) => <Tag>{MODERATION_STATUS_TEXT[row.moderation_status]}</Tag> }, { title: '卖家', render: (_, row) => row.seller.display_name }, { title: '学校', render: (_, row) => row.school.name },
        { title: '操作', render: (_, row) => <Space wrap>
          <Button disabled={busy} onClick={() => { setReason(''); setMessage(''); setDialog({ item: row, action: 'force_off' }) }}>强制下架</Button>
          {row.moderation_status === 'pending_review' && <Popconfirm title="确认放行误报？" onConfirm={() => run(() => takedownProduct(row.id, { action: 'dismiss' }))}><Button disabled={busy}>误报放行</Button></Popconfirm>}
          <Tooltip title={!row.forced_off ? '卖家主动下架' : undefined}><span><Popconfirm title="确认恢复商品？" onConfirm={() => run(() => takedownProduct(row.id, { action: 'restore' }), true)}><Button disabled={busy || !row.forced_off}>恢复上架</Button></Popconfirm></span></Tooltip>
          <Tooltip title={row.active_order_count > 0 ? '存在进行中订单' : row.status === 'sold' ? '已售商品不可删除' : undefined}><span><Button disabled={busy || row.active_order_count > 0 || row.status === 'sold'} onClick={() => { setReason(''); setMessage(''); setDialog({ item: row, action: 'delete' }) }}>删除</Button></span></Tooltip>
        </Space> },
      ]} />
    </div>
    <Modal title={dialog?.action === 'delete' ? '删除商品' : '强制下架'} destroyOnHidden open={dialog !== null} confirmLoading={busy} onCancel={() => !busy && setDialog(null)} onOk={submit} okText="确认" cancelText="取消"><label htmlFor="product-reason">处置原因（必填，1–200 字）</label><Input.TextArea id="product-reason" autoFocus value={reason} onChange={e => setReason(e.target.value)} required aria-invalid={Boolean(message)} aria-describedby={message ? 'product-reason-count product-reason-error' : 'product-reason-count'} /><p id="product-reason-count">{Array.from(reason).length}/200 字</p>{message && <p id="product-reason-error" role="alert">{message}</p>}</Modal>
  </section>
}
