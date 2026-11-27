import { useCallback, useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, Form, InputNumber, Statistic, theme } from 'antd'
import { Column, Line } from '@ant-design/charts'
import { getStatsOverview, getStatsTrend } from '../../api/admin'
import type { components } from '../../api/types'
import { CHART_NEUTRAL_PALETTE } from '../../styles/theme'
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
  const palette = CHART_NEUTRAL_PALETTE
  // 图表刻度/网格/文字配色对齐固定明亮浅灰主题（tokens.css 与 theme.ts），并把 G2 轴文字与刻度默认
  // 偏低的不透明度压回 1，保证可读性；刻度与网格按次级灰阶弱化，不抢眼。
  // G2 5.4.8 默认 axis.line=false：component/axis.js 据其注入 lineOpacity:0 使整条轴线不可见，
  // 故 lineStroke / lineStrokeOpacity 是无效死键，这里不再配置；可见结构线只有刻度与网格。
  const axisStyle = {
    labelFill: token.colorTextSecondary,
    labelOpacity: 1,
    tickStroke: token.colorTextTertiary,
    tickOpacity: 1,
    gridStroke: token.colorBorderSecondary,
    gridStrokeOpacity: 1,
  }
  const legendText = { itemLabelFill: token.colorText, itemLabelFillOpacity: 1 }
  const distribution = (overview?.category_distribution ?? []).slice().sort((a, b) => b.product_count - a.product_count || a.category_id - b.category_id)
  const topCategories = distribution.slice(0, 10)
  const restCategories = distribution.slice(10)
  // 图例限额：前 10 项 + 其余合并为「其他（N 类）」，合并项取剩余分类商品数之和，数值不丢。
  // 剩余恰 1 类时不合并（否则唯一分类会丢掉真名），此时图例最多 11 项真实分类。
  const shouldMergeRest = restCategories.length > 1
  const chartDistribution = shouldMergeRest
    ? [...topCategories, { category_id: -1, category_name: `其他（${restCategories.length} 类）`, product_count: restCategories.reduce((sum, c) => sum + c.product_count, 0) }]
    : distribution
  const distributionLabel = shouldMergeRest
    ? `商品分类分布，共 ${distribution.length} 个分类，图中显示商品数最多的 ${topCategories.length} 项，其余 ${restCategories.length} 类合并为「其他（${restCategories.length} 类）」；完整数值见下方表格`
    : `商品分类分布，共 ${distribution.length} 个分类，图中全部展示；完整数值见下方表格`
  return <section className="admin-stats">
    <h1>数据统计</h1>
    {error && <Alert type="error" role="alert" title={error} action={<Button onClick={() => void loadOverview()}>重试</Button>} />}
    {loading && <p role="status">正在加载概览…</p>}
    {overview && <><div className="admin-stats__metrics">{[['用户', overview.user_count], ['认证通过', overview.approved_count], ['认证待审核申请', overview.pending_review_count], ['商品', overview.product_count], ['在售商品', overview.on_sale_count], ['已售商品', overview.sold_count], ['订单', overview.order_count], ['成交额', formatPrice(overview.gmv_total)]].map(([label, value]) => <Card key={label}><Statistic title={label} value={value} /></Card>)}</div>
      <Card title="商品分类分布">{overview.category_distribution.length ? <><div className="admin-stats__chart" role="img" aria-label={distributionLabel}><div aria-hidden="true"><Column autoFit data={chartDistribution} xField="category_name" yField="product_count" colorField="category_name" scale={{ color: { range: palette } }} axis={{ x: axisStyle, y: axisStyle }} legend={{ color: legendText }} /></div></div><details><summary>查看分类分布数值表</summary><div className="admin-stats__table admin-scroll-region" role="region" aria-label="商品分类分布数值表，可横向滚动" tabIndex={0}><table><caption>商品分类分布</caption><thead><tr><th scope="col">分类</th><th scope="col">商品数</th></tr></thead><tbody>{overview.category_distribution.map(c => <tr key={c.category_id}><th scope="row">{c.category_name}</th><td>{c.product_count}</td></tr>)}</tbody></table></div></details></> : <p>暂无分类分布数据</p>}</Card></>}
    <Card title="近期趋势"><Form layout="inline" onFinish={() => { if (days != null && Number.isInteger(days) && days >= 1 && days <= 30) void loadTrend(days) }}><Form.Item label="最近天数（1–30）"><InputNumber min={1} max={30} precision={0} value={days} onChange={setDays} aria-label="最近天数（1至30）" /></Form.Item><Button htmlType="submit" disabled={days == null || !Number.isInteger(days) || days < 1 || days > 30} loading={trendLoading} aria-busy={trendLoading}>查询</Button></Form>
      <p>按创建日归属，金额随订单当前状态统计</p>
      {trendError && <Alert type="error" role="alert" title={trendError} action={<Button onClick={() => { if (days != null) void loadTrend(days) }}>重试</Button>} />}
      {trendLoading && <p role="status">正在加载趋势…</p>}
      {trend && points.length === 0 && <p role="status">所选时段暂无趋势数据，可调整查询天数</p>}
      {trend && points.length > 0 && <><p>最近 {trend.days} 天（含当日）</p><div className="admin-stats__chart" role="img" aria-label={`新增用户、商品及订单趋势，${points[0]?.date ?? ''} 至 ${points.at(-1)?.date ?? ''}；具体数值见下方表格`}><div aria-hidden="true"><Column autoFit data={counts} xField="date" yField="value" colorField="metric" group scale={{ color: { range: palette } }} axis={{ x: axisStyle, y: axisStyle }} legend={{ color: legendText }} /></div></div><div className="admin-stats__chart" role="img" aria-label="成交额趋势，具体金额见下方表格"><div aria-hidden="true"><Line autoFit data={points} xField="date" yField="gmv" style={{ stroke: token.colorPrimary }} axis={{ x: axisStyle, y: axisStyle }} /></div></div>
        <details><summary>查看趋势数值表</summary><div className="admin-stats__table admin-scroll-region" role="region" aria-label="每日新增及成交额数值表，可横向滚动" tabIndex={0}><table><caption>每日新增及成交额</caption><thead><tr><th scope="col">日期</th><th scope="col">新增用户</th><th scope="col">新增商品</th><th scope="col">新增订单</th><th scope="col">成交额</th></tr></thead><tbody>{points.map(p => <tr key={p.date}><th scope="row">{p.date}</th><td>{p.new_users}</td><td>{p.new_products}</td><td>{p.new_orders}</td><td>{formatPrice(p.gmv)}</td></tr>)}</tbody></table></div></details></>}
    </Card>
  </section>
}
