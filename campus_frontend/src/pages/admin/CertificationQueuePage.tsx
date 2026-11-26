import { useCallback, useRef, useState } from 'react'
import { Button, Card, Image, Input, Modal, Pagination, Popconfirm, Segmented, Space } from 'antd'
import { listCertifications, reviewCertification } from '../../api/admin'
import type { components } from '../../api/types'
import { PageHeader } from '../../components/PageHeader'
import { useQueryList } from '../../hooks/useQueryList'

type Item = components['schemas']['CertificationAdminItem']

export function CertificationQueuePage() {
  const [status, setStatus] = useState<Item['status']>('pending')
  const [page, setPage] = useState(1)
  const [reject, setReject] = useState<Item | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const busyRef = useRef(false)
  const [message, setMessage] = useState('')
  const fetcher = useCallback(() => listCertifications({ status, page, page_size: 20 }), [status, page])
  const { data, fetching, error, retry } = useQueryList(fetcher)
  async function submit(item: Item, action: 'approve' | 'reject') {
    if (busyRef.current || fetching) return
    if (action === 'reject' && (!reason.trim() || Array.from(reason).length > 200)) { setMessage('请填写 1–200 字的驳回原因'); return }
    busyRef.current = true
    setBusy(true); setMessage('')
    try {
      await reviewCertification(item.id, action === 'approve' ? { action } : { action, reason })
      setReject(null); setReason(''); retry()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : '操作失败，请重试')
      retry()
    } finally { busyRef.current = false; setBusy(false) }
  }
  return <section aria-busy={fetching || busy}>
    <PageHeader title="认证审核" description="按申请时间处理校园认证" />
    <Segmented aria-label="认证状态" value={status} onChange={value => { setStatus(value as Item['status']); setPage(1) }} options={[{ label: '待审核', value: 'pending' }, { label: '已通过', value: 'approved' }, { label: '已驳回', value: 'rejected' }]} />
    {(error || message) && <p role="alert">{message || error} {error && <Button onClick={retry}>重试</Button>}</p>}
    {fetching && <p role="status">正在加载…</p>}
    {!fetching && !error && !data?.items.length && <p role="status">{status === 'pending' ? '暂无待审核申请' : '所选状态暂无申请，可切换状态查看'}</p>}
    <div>
      {!fetching && !error && data?.items.map(item => <Card key={item.id} title={item.applicant.display_name}>
        <p>学校：{item.school.name}{item.campus ? ` / ${item.campus.name}` : ''}</p>
        <p>学号：{item.student_no}　姓名：{item.real_name}</p>
        <p>申请时间：{item.created_at}</p>
        <Image width={160} src={item.student_card_image.url} alt={`${item.applicant.display_name}的学生证`} />
        {item.reject_reason && <p>驳回原因：{item.reject_reason}</p>}
        {item.status === 'pending' && <p><Space wrap><Popconfirm title="确认通过该认证申请？" onConfirm={() => submit(item, 'approve')} okButtonProps={{ loading: busy }}><Button type="primary" disabled={busy}>通过</Button></Popconfirm><Button disabled={busy} onClick={() => { setMessage(''); setReason(''); setReject(item) }}>驳回</Button></Space></p>}
      </Card>)}
    </div>
    {data && <Pagination current={page} pageSize={20} total={data.total} onChange={setPage} showSizeChanger={false} />}
    <Modal title="驳回认证申请" destroyOnHidden open={reject !== null} confirmLoading={busy} onCancel={() => !busy && setReject(null)} onOk={() => { if (reject) void submit(reject, 'reject') }} okText="确认驳回" cancelText="取消">
      <label htmlFor="reject-reason">驳回原因（必填，1–200 字）</label>
      <Input.TextArea id="reject-reason" autoFocus value={reason} onChange={e => setReason(e.target.value)} required aria-invalid={Boolean(message)} aria-describedby={message ? 'reject-count reject-error' : 'reject-count'} />
      <p id="reject-count">{Array.from(reason).length}/200 字</p>
      {message && <p id="reject-error" role="alert">{message}</p>}
    </Modal>
  </section>
}
