import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Button, Form, Input, InputNumber, Modal, Space, Switch, Table } from 'antd'
import { createCategory, listAdminCategories, updateCategory } from '../../api/admin'
import type { components } from '../../api/types'
import './CategoryManagePage.css'

type Category = components['schemas']['CategoryManageItem']
type Values = components['schemas']['CategoryUpsertInput']
export default function CategoryManagePage() {
  const [items, setItems] = useState<Category[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [listError, setListError] = useState('')
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Category | null>(null)
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<Values>()
  const reordering = useRef(false)
  const generation = useRef(0)
  const load = useCallback(async () => {
    const current = ++generation.current
    setLoading(true)
    try {
      const list = await listAdminCategories()
      if (generation.current !== current) return
      setItems(list)
      setListError('')
    } catch (e) {
      if (generation.current === current) setListError(e instanceof Error ? e.message || '加载失败' : '加载失败')
    } finally {
      if (generation.current === current) setLoading(false)
    }
  }, [])
  useEffect(() => {
    let active = true
    const lifetime = generation
    void Promise.resolve().then(() => { if (active) void load() })
    return () => { active = false; lifetime.current++ }
  }, [load])
  const begin = (item: Category | null) => { setEditing(item); form.resetFields(); form.setFieldsValue(item ? { name: item.name, sort_order: item.sort_order } : { name: '', sort_order: 0 }); setOpen(true) }
  const save = async (values: Values) => { setBusy(true); setError(''); try { if (editing) await updateCategory(editing.id, values); else await createCategory(values); setOpen(false); await load() } catch (e) { setError(e instanceof Error ? e.message : '保存失败') } finally { setBusy(false) } }
  const change = async (item: Category, changes: Partial<Values>) => { setBusy(true); setError(''); try { await updateCategory(item.id, { name: item.name, ...changes }); await load() } catch (e) { setError(e instanceof Error ? e.message : '操作失败') } finally { setBusy(false) } }
  // 接口只支持单项写入：先核对快照，依次重排，再以服务端列表核验。
  // 多次写入不具备原子性；失败或并发变更时必须保留已写入事实并重新读取。
  const move = async (item: Category, direction: -1 | 1) => {
    if (reordering.current || busy) return
    const index = items.findIndex(c => c.id === item.id)
    const target = index + direction
    if (index < 0 || target < 0 || target >= items.length) return
    reordering.current = true; setBusy(true); setError('')
    let wrote = false
    try {
      const current = await listAdminCategories()
      if (current.length !== items.length || current.some((c, i) => c.id !== items[i].id || c.sort_order !== items[i].sort_order || c.name !== items[i].name)) {
        setItems(current); setError('分类列表已变化，请检查后重新排序。'); return
      }
      const desired = [...current]
      ;[desired[index], desired[target]] = [desired[target], desired[index]]
      for (let i = 0; i < desired.length; i++) {
        const category = desired[i]
        if (category.sort_order !== i) {
          // 发出请求后即可能写入，即便随后遇到超时也不能假定回滚。
          wrote = true
          await updateCategory(category.id, { name: category.name, sort_order: i })
        }
      }
      const refreshed = await listAdminCategories()
      setItems(refreshed)
      if (refreshed.length !== desired.length || refreshed.some((c, i) => c.id !== desired[i].id)) setError('排序期间列表发生变化，请核对当前顺序。')
    } catch (e) {
      let refreshed = false
      try {
        setItems(await listAdminCategories())
        refreshed = true
      } catch {
        setListError('分类列表重新读取失败，请重试加载后再操作。')
      }
      setError(`${wrote ? '排序可能部分生效或结果未确定' : '排序未开始'}：${e instanceof Error ? e.message : '请求失败'}。${refreshed ? '已重新读取，请核对当前顺序。' : ''}`)
    } finally { reordering.current = false; setBusy(false) }
  }
  return <section className="category-manage" aria-busy={busy || loading}>
    <header><h1>分类管理</h1><Button type="primary" onClick={() => begin(null)}>新增分类</Button></header>
    <p>停用分类不影响已有商品引用；排序值越小越靠前。上下移会依次调整多个分类的排序值，不是原子操作；请避免多人同时排序。</p>
    {error && <Alert type="error" role="alert" title={error} showIcon closable={{ onClose: () => setError('') }} />}
    {listError && <Alert type="error" role="alert" title={listError} showIcon action={<Button disabled={busy} loading={loading} aria-busy={loading} onClick={() => void load()}>重试加载</Button>} />}
    <div className="admin-scroll-region" role="region" aria-label="分类表格，可纵向与横向滚动" tabIndex={0}><Table<Category> rowKey="id" loading={loading} dataSource={listError ? [] : items} pagination={false} locale={{ emptyText: loading || listError ? null : <span role="status">暂无分类，可新增分类</span> }} columns={[
      { title: '名称', dataIndex: 'name', rowScope: 'row' },
      { title: '排序值', dataIndex: 'sort_order' },
      { title: '在售数 / 全部', render: (_, item) => `${item.on_sale_count} / ${item.product_count}` },
      { title: '状态', render: (_, item) => <Space><Switch className="admin-status-switch" checked={item.status === 'enabled'} disabled={busy} aria-label={`${item.name}启用状态`} onChange={checked => void change(item, { status: checked ? 'enabled' : 'disabled' })} />{item.status === 'enabled' ? '启用' : '停用'}</Space> },
      { title: '操作', render: (_, item, index) => <Space wrap><Button disabled={busy} onClick={() => begin(item)}>编辑</Button><Button disabled={busy || index === 0} aria-label={`${item.name}上移一位`} onClick={() => void move(item, -1)}>上移</Button><Button disabled={busy || index === items.length - 1} aria-label={`${item.name}下移一位`} onClick={() => void move(item, 1)}>下移</Button></Space> },
    ]} /></div>
    <Modal title={editing ? '编辑分类' : '新增分类'} open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={busy} destroyOnHidden>
      {error && <Alert type="error" role="alert" title={error} />}
      <Form form={form} layout="vertical" onFinish={save}><Form.Item name="name" label="分类名称" rules={[{ required: true, whitespace: true, max: 50 }]}><Input maxLength={50} /></Form.Item><Form.Item name="sort_order" label="排序值" rules={[{ required: true, type: 'integer', min: 0, message: '请输入非负整数' }]}><InputNumber min={0} precision={0} /></Form.Item></Form>
    </Modal>
  </section>
}
