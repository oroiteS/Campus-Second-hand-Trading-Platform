import { useCallback, useEffect, useState } from 'react'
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
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<Category | null>(null)
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<Values>()
  const load = useCallback(async () => { setLoading(true); setError(''); try { setItems(await listAdminCategories()) } catch (e) { setError(e instanceof Error ? e.message : '加载失败') } finally { setLoading(false) } }, [])
  useEffect(() => { void load() }, [load])
  const begin = (item: Category | null) => { setEditing(item); form.resetFields(); form.setFieldsValue(item ? { name: item.name, sort_order: item.sort_order } : { name: '', sort_order: 0 }); setOpen(true) }
  const save = async (values: Values) => { setBusy(true); setError(''); try { if (editing) await updateCategory(editing.id, values); else await createCategory(values); setOpen(false); await load() } catch (e) { setError(e instanceof Error ? e.message : '保存失败') } finally { setBusy(false) } }
  const change = async (item: Category, changes: Partial<Values>) => { setBusy(true); setError(''); try { await updateCategory(item.id, { name: item.name, ...changes }); await load() } catch (e) { setError(e instanceof Error ? e.message : '操作失败') } finally { setBusy(false) } }
  return <section className="category-manage" aria-busy={busy || loading}>
    <header><h1>分类管理</h1><Button type="primary" onClick={() => begin(null)}>新增分类</Button></header>
    <p>停用分类不影响已有商品引用；排序值越小越靠前，可直接编辑排序值。</p>
    {error && <Alert type="error" role="alert" message={error} showIcon closable onClose={() => setError('')} />}
    <Table<Category> rowKey="id" loading={loading} dataSource={items} pagination={false} scroll={{ x: true }} locale={{ emptyText: '暂无分类' }} columns={[
      { title: '名称', dataIndex: 'name', rowScope: 'row' },
      { title: '排序值', dataIndex: 'sort_order' },
      { title: '在售数 / 全部', render: (_, item) => `${item.on_sale_count} / ${item.product_count}` },
      { title: '状态', render: (_, item) => <Space><Switch checked={item.status === 'enabled'} disabled={busy} aria-label={`${item.name}启用状态`} onChange={checked => void change(item, { status: checked ? 'enabled' : 'disabled' })} />{item.status === 'enabled' ? '启用' : '停用'}</Space> },
      { title: '操作', render: (_, item) => <Space wrap><Button onClick={() => begin(item)}>编辑</Button><Button disabled={busy || item.sort_order === 0} aria-label={`${item.name}排序值减一`} onClick={() => void change(item, { sort_order: item.sort_order - 1 })}>排序值 −1</Button><Button disabled={busy} aria-label={`${item.name}排序值加一`} onClick={() => void change(item, { sort_order: item.sort_order + 1 })}>排序值 +1</Button></Space> },
    ]} />
    {error && <Button onClick={() => void load()}>重试加载</Button>}
    <Modal title={editing ? '编辑分类' : '新增分类'} open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={busy} destroyOnHidden>
      {error && <Alert type="error" role="alert" message={error} />}
      <Form form={form} layout="vertical" onFinish={save}><Form.Item name="name" label="分类名称" rules={[{ required: true, whitespace: true, max: 50 }]}><Input maxLength={50} /></Form.Item><Form.Item name="sort_order" label="排序值" rules={[{ required: true, type: 'integer', min: 0, message: '请输入非负整数' }]}><InputNumber min={0} precision={0} /></Form.Item></Form>
    </Modal>
  </section>
}
