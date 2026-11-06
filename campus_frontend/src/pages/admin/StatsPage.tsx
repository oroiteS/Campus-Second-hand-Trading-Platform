import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, Form, InputNumber, Statistic, theme } from 'antd'
import { Column, Line } from '@ant-design/charts'
import { getStatsOverview, getStatsTrend } from '../../api/admin'
import type { components } from '../../api/types'
import { formatPrice } from '../../utils/format'
import './StatsPage.css'

type Overview = components['schemas']['StatsOverview']
type Trend = components['schemas']['StatsTrend']
export default function StatsPage() {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [trend, setTrend] = useState<Trend | null>(null)
  const [days, setDays] = useState<number | null>(7)
  const [loading, setLoading] = useState(true)
  const [trendLoading, setTrendLoading] = useState(true)
  const [error, setError] = useState('')
  const [trendError, setTrendError] = useState('')
  const serial = useRef(0)
  const { token } = theme.useToken()
  const loadOverview = useCallback(async () => { setLoading(true); setError(''); try { setOverview(await getStatsOverview()) } catch (e) { setError(e instanceof Error ? e.message : '概览加载失败') } finally { setLoading(false) } }, [])
  const loadTrend = useCallback(async (n: number) => { const request = ++serial.current; setTrendLoading(true); setTrendError(''); setTrend(null); try { const value = await getStatsTrend({ days: n }); if (request === serial.current) setTrend(value) } catch (e) { if (request === serial.current) setTrendError(e instanceof Error ? e.message : '趋势加载失败') } finally { if (request === serial.current) setTrendLoading(false) } }, [])
  useEffect(() => {
    let active = true
    const generation = serial
    void Promise.resolve().then(() => { if (active) { void loadOverview(); void loadTrend(7) } })
    return () => { active = false; generation.current++ }
  }, [loadOverview, loadTrend])
  const points = trend?.points || []
  const counts = points.flatMap(p => [{ date: p.date, metric: '新增用户', value: p.new_users }, { date: p.date, metric: '新增商品', value: p.new_products }, { date: p.date, metric: '新增订单', value: p.new_orders }])
  const palette = [token.colorPrimary, token.colorSuccess, token.colorWarning]
  return <section className="admin-stats">
    <h1>数据统计</h1>
    {error && <Alert type="error" role="alert" message={error} action={<Button onClick={() => void loadOverview()}>重试</Button>} />}
    {loading && <p role="status">正在加载概览…</p>}
    {overview && <><div className="admin-stats__metrics">{[['用户', overview.user_count], ['认证通过', overview.approved_count], ['认证待审核申请', overview.pending_review_count], ['商品', overview.product_count], ['在售商品', overview.on_sale_count], ['已售商品', overview.sold_count], ['订单', overview.order_count], ['成交额', formatPrice(overview.gmv_total)]].map(([label, value]) => <Card key={label}><Statistic title={label} value={value} /></Card>)}</div>
      <Card title="商品分类分布">{overview.category_distribution.length ? <><div role="img" aria-label={`商品分类分布，共 ${overview.category_distribution.length} 个分类；具体数值见下方表格`}><div aria-hidden="true"><Column data={overview.category_distribution} xField="category_name" yField="product_count" colorField="category_name" scale={{ color: { range: palette } }} /></div></div><details><summary>查看分类分布数值表</summary><div className="admin-stats__table" role="region" aria-label="商品分类分布数值表，可横向滚动" tabIndex={0}><table><caption>商品分类分布</caption><thead><tr><th scope="col">分类</th><th scope="col">商品数</th></tr></thead><tbody>{overview.category_distribution.map(c => <tr key={c.category_id}><th scope="row">{c.category_name}</th><td>{c.product_count}</td></tr>)}</tbody></table></div></details></> : <p>暂无分类分布数据</p>}</Card></>}
    <Card title="近期趋势"><Form layout="inline" onFinish={() => { if (days != null && Number.isInteger(days) && days >= 1 && days <= 30) void loadTrend(days) }}><Form.Item label="最近天数（1–30）"><InputNumber min={1} max={30} precision={0} value={days} onChange={setDays} aria-label="最近天数（1至30）" /></Form.Item><Button htmlType="submit" disabled={days == null || !Number.isInteger(days) || days < 1 || days > 30} loading={trendLoading}>查询</Button></Form>
      <p>按创建日归属，金额随订单当前状态统计</p>
      {trendError && <Alert type="error" role="alert" message={trendError} action={<Button onClick={() => { if (days != null) void loadTrend(days) }}>重试</Button>} />}
      {trendLoading && <p role="status">正在加载趋势…</p>}
      {trend && <><p>最近 {trend.days} 天（含当日）</p><div role="img" aria-label={`新增用户、商品及订单趋势，${points[0]?.date ?? ''} 至 ${points.at(-1)?.date ?? ''}；具体数值见下方表格`}><div aria-hidden="true"><Column data={counts} xField="date" yField="value" colorField="metric" group scale={{ color: { range: palette } }} /></div></div><div role="img" aria-label="成交额趋势，具体金额见下方表格"><div aria-hidden="true"><Line data={points} xField="date" yField="gmv" style={{ stroke: token.colorPrimary }} /></div></div>
        <details><summary>查看趋势数值表</summary><div className="admin-stats__table" role="region" aria-label="每日新增及成交额数值表，可横向滚动" tabIndex={0}><table><caption>每日新增及成交额</caption><thead><tr><th scope="col">日期</th><th scope="col">新增用户</th><th scope="col">新增商品</th><th scope="col">新增订单</th><th scope="col">成交额</th></tr></thead><tbody>{points.map(p => <tr key={p.date}><th scope="row">{p.date}</th><td>{p.new_users}</td><td>{p.new_products}</td><td>{p.new_orders}</td><td>{formatPrice(p.gmv)}</td></tr>)}</tbody></table></div></details></>}
    </Card>
  </section>
}
