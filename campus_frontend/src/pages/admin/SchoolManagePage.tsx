import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Button, Card, Form, Input, Modal, Select, Space, Switch, Table, Tag } from 'antd'
import { createSchool, importSchools, listSchools, updateSchool } from '../../api/admin'
import { ApiError } from '../../api/http'
import { USE_MOCK } from '../../api/config'
import type { components } from '../../api/types'
import csvTemplate from '../../assets/school-import-template.csv?url'
import xlsxTemplate from '../../assets/school-import-template.xlsx?url'
import { filterSchools } from './schoolFilter'
import './SchoolManagePage.css'

type School = components['schemas']['SchoolManageItem']
type InputBody = components['schemas']['SchoolUpsertInput']
type Campus = { id?: number; name: string; status?: 'enabled' | 'disabled' }
type Values = { name: string; multi_campus: boolean; campuses?: Campus[]; merge_campus_id?: number }
type ImportResult = components['schemas']['SchoolImportResult']

export default function SchoolManagePage() {
  const [schools, setSchools] = useState<School[]>([])
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [listError, setListError] = useState('')
  const [error, setError] = useState('')
  const [importError, setImportError] = useState('')
  const [result, setResult] = useState<ImportResult | null>(null)
  const [keyword, setKeyword] = useState('')
  const [editing, setEditing] = useState<School | null>(null)
  const [open, setOpen] = useState(false)
  const [form] = Form.useForm<Values>()
  const importController = useRef<AbortController | null>(null)
  const generation = useRef(0)
  const multi = Form.useWatch('multi_campus', form)
  const campuses = Form.useWatch('campuses', form) || []
  const merging = !!editing?.multi_campus && multi === false
  const visibleSchools = useMemo(() => filterSchools(schools, keyword), [schools, keyword])
  const load = useCallback(async () => {
    const current = ++generation.current
    setLoading(true)
    try {
      const list = await listSchools()
      if (generation.current !== current) return
      setSchools(list)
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
    const pendingImport = importController
    void Promise.resolve().then(() => { if (active) void load() })
    return () => { active = false; lifetime.current++; pendingImport.current?.abort(); pendingImport.current = null }
  }, [load])
  const begin = (school: School | null) => {
    setEditing(school); form.resetFields(); form.setFieldsValue(school ? { name: school.name, multi_campus: school.multi_campus, campuses: school.campuses.map(c => ({ ...c })) } : { name: '', multi_campus: false, campuses: [] }); setOpen(true)
  }
  const showError = (e: unknown) => {
    if (e instanceof ApiError && e.code === 9001 && e.data && typeof e.data === 'object' && 'fields' in e.data && typeof e.data.fields === 'object' && e.data.fields) {
      const fields = e.data.fields as Record<string, unknown>
      const known = ['name', 'multi_campus', 'campuses', 'merge_campus_id'] as const
      form.setFields(known.filter(name => fields[name] != null).map(name => ({ name, errors: [String(fields[name])] })))
    }
    setError(e instanceof Error ? e.message : '操作失败')
  }
  const save = async (values: Values) => {
    if (merging && !values.campuses?.some(c => c.id === values.merge_campus_id)) { form.setFields([{ name: 'merge_campus_id', errors: ['请选择提交集合中的保留校区'] }]); return }
    const body = { name: values.name, multi_campus: values.multi_campus, ...(values.multi_campus || merging ? { campuses: values.campuses || [] } : {}), ...(merging ? { merge_campus_id: values.merge_campus_id } : {}) } as InputBody
    setBusy(true); setError('')
    try { if (editing) await updateSchool(editing.id, body); else await createSchool(body); setOpen(false); await load() } catch (e) { showError(e) } finally { setBusy(false) }
  }
  const toggle = async (school: School, checked: boolean) => {
    setBusy(true); setError('')
    const body = { name: school.name, multi_campus: school.multi_campus, status: checked ? 'enabled' : 'disabled', ...(school.multi_campus ? { campuses: school.campuses } : {}) } as InputBody
    try { await updateSchool(school.id, body); await load() } catch (e) { showError(e) } finally { setBusy(false) }
  }
  const upload = async (file: File) => {
    if (importController.current || busy) return
    setImportError(''); setResult(null)
    if (!/\.(csv|xlsx)$/i.test(file.name)) { setImportError('请选择 CSV 或 XLSX 文件'); return }
    if (file.size > 2 * 1024 * 1024) { setImportError('9001：文件超过 2MB 限制'); return }
    const controller = new AbortController()
    importController.current = controller
    const isCurrent = () => importController.current === controller && !controller.signal.aborted
    setBusy(true)
    try {
      const imported = await importSchools(file, { signal: controller.signal })
      if (!isCurrent()) return
      setResult(imported)
      await load()
    } catch (e) {
      if (!isCurrent()) return
      const status = e instanceof ApiError && 'status' in e && typeof e.status === 'number' ? e.status : undefined
      if (e instanceof ApiError && status === 422 && e.code === 6001) {
        setImportError(`6001：${e.message}`)
      } else if (e instanceof ApiError && status === 422 && e.code === 9001) {
        const data = e.data
        const fields = data && typeof data === 'object' && 'fields' in data ? data.fields : undefined
        const fileError = fields && typeof fields === 'object' && 'file' in fields && typeof fields.file === 'string' ? fields.file : ''
        setImportError(`9001：${e.message}${fileError ? `：${fileError}` : ''}`)
      } else {
        const detail = e instanceof Error ? e.message : '导入请求未完成'
        setImportError(`${detail} 导入结果可能未知，请勿重复导入；请刷新学校列表${USE_MOCK ? '' : '并查看操作日志'}核查。`)
      }
    } finally {
      if (importController.current === controller) { importController.current = null; setBusy(false) }
    }
  }
  return <section className="school-manage" aria-busy={loading || busy}>
    <header><h1>学校管理</h1><Button type="primary" onClick={() => begin(null)}>新增学校</Button></header>
    {error && <Alert type="error" role="alert" title={error} showIcon closable={{ onClose: () => setError('') }} />}
    <Card title="批量导入学校"><p>≤1000 数据行（不含表头） / ≤2MB / 三列表头：学校名称,是否多校区,校区名称 / 一行一校，多校区用中文分号；或英文分号 ; 分隔。</p>
      {USE_MOCK ? <p id="school-import-warning">模拟模式仅处理可信的本地样例文件，不适用于不可信文件；请勿选择来源不明或未经信任的文件。</p> : <p id="school-import-warning">导入中离开页面或请求中断时，结果可能未知；取消等待不代表服务端撤销。请勿重复导入，重新进入后核对学校列表及操作日志。</p>}
      <Space wrap className="school-manage__import-actions"><a href={csvTemplate} download="school-import-template.csv">下载 CSV 模板</a><a href={xlsxTemplate} download="school-import-template.xlsx">下载 XLSX 模板</a><label className="school-manage__upload">选择文件 <input type="file" accept=".csv,.xlsx" aria-describedby="school-import-warning" disabled={busy} onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void upload(file) }} /></label></Space>
      {importError && <Alert type="error" role="alert" title={importError} />}
      {result && <><p role="status">共 {result.total_rows} 行，成功 {result.success_count} 行，失败 {result.failure_count} 行</p><div className="admin-scroll-region" role="region" aria-label="学校导入结果表格，可横向滚动" tabIndex={0}><Table size="small" pagination={false} rowKey={(row) => String(row.row)} dataSource={result.failures} columns={[{ title: '原始结束行号', dataIndex: 'row' }, { title: '原因', dataIndex: 'reason' }]} /></div></>}
    </Card>
    <div className="school-manage__search">
      <Input allowClear value={keyword} onChange={e => setKeyword(e.target.value)} placeholder="搜索学校名称或校区名称" aria-label="搜索学校名称或校区名称" />
      {!loading && !listError && <p className="school-manage__count" role="status">共 {schools.length} 所学校，匹配 {visibleSchools.length} 所</p>}
    </div>
    {listError && <Alert type="error" role="alert" title={listError} showIcon action={<Button disabled={busy} loading={loading} aria-busy={loading} onClick={() => void load()}>重试加载</Button>} />}
    <div className="school-manage__list admin-scroll-region" role="region" aria-label="学校列表，可纵向滚动" tabIndex={0}>{loading ? <p role="status">加载中…</p> : listError ? null : schools.length === 0 ? <p role="status">暂无学校，可新增或导入学校</p> : visibleSchools.length === 0 ? <div className="school-manage__empty"><p role="status">没有匹配的学校，试试其他关键词</p><Button onClick={() => setKeyword('')}>清空关键词</Button></div> : visibleSchools.map(s => <Card key={s.id} className={s.status === 'disabled' ? 'school-manage__disabled' : ''} title={s.name} extra={<Button onClick={() => begin(s)}>编辑</Button>}><p>{s.multi_campus ? '多校区' : '单校区'} · {s.status === 'enabled' ? '启用' : '停用'}</p><p>{s.campuses.map(c => <Tag key={c.id}>{c.name}{c.status === 'disabled' ? '（停用）' : ''}</Tag>)}</p><Switch className="admin-status-switch" checked={s.status === 'enabled'} disabled={busy} aria-label={`${s.name}启用状态`} onChange={v => void toggle(s, v)} /></Card>)}</div>
    <Modal title={editing ? '编辑学校' : '新增学校'} open={open} onCancel={() => setOpen(false)} onOk={() => form.submit()} confirmLoading={busy} destroyOnHidden>
      {error && <Alert type="error" role="alert" title={error} />}
      <Form form={form} layout="vertical" onFinish={save} initialValues={{ multi_campus: false, campuses: [] }}>
        <Form.Item name="name" label="学校名称" rules={[{ required: true, whitespace: true, max: 50 }]}><Input maxLength={50} /></Form.Item>
        <Form.Item name="multi_campus" label="多校区" valuePropName="checked"><Switch /></Form.Item>
        {(multi || merging) && <Form.List name="campuses" rules={[{ validator: async (_, value: Campus[] | undefined) => { if (!value?.length) throw new Error('至少保留一个校区') } }]}>{(fields, { add, remove }, { errors }) => <><p>校区列表（删除行将请求删除该校区）</p>{fields.map(field => <Space key={field.key} align="baseline" wrap><Form.Item name={[field.name, 'id']} hidden><Input /></Form.Item><Form.Item name={[field.name, 'status']} hidden><Input /></Form.Item><Form.Item name={[field.name, 'name']} label={`校区 ${field.name + 1}`} rules={[{ required: true, whitespace: true, max: 64 }]}><Input maxLength={64} /></Form.Item><Button onClick={() => remove(field.name)}>删除校区 {field.name + 1}</Button></Space>)}<Form.ErrorList errors={errors} /><Button onClick={() => add({ name: '' })}>添加校区</Button></>}</Form.List>}
        {merging && <><Alert type="warning" title="其他校区的绑定用户/历史申请/商品归属将迁移至保留校区，其余校区将被删除" /><Form.Item name="merge_campus_id" label="保留校区" rules={[{ required: true, message: '请选择保留校区' }]}><Select options={campuses.filter(c => c?.id != null).map(c => ({ value: c.id, label: c.name || `校区 ${c.id}` }))} /></Form.Item></>}
      </Form>
    </Modal>
  </section>
}
