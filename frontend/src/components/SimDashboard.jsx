import React, { useState, useEffect, useCallback } from 'react'
import axios from 'axios'

const API = '/api'

export default function SimDashboard() {
  const [stats, setStats] = useState(null)
  const [summary, setSummary] = useState([])
  const [trades, setTrades] = useState([])
  const [tradeTotal, setTradeTotal] = useState(0)
  const [filterDate, setFilterDate] = useState('')
  const [filterCity, setFilterCity] = useState('')
  const [page, setPage] = useState(0)
  const [running, setRunning] = useState(false)
  const [daysBack, setDaysBack] = useState(7)
  const PAGE_SIZE = 50

  const fetchStats = useCallback(() => {
    axios.get(`${API}/sim/stats`).then(r => setStats(r.data)).catch(() => {})
  }, [])

  const fetchSummary = useCallback(() => {
    axios.get(`${API}/sim/summary?limit=30`).then(r => setSummary(r.data)).catch(() => {})
  }, [])

  const fetchTrades = useCallback(() => {
    const params = { limit: PAGE_SIZE, offset: page * PAGE_SIZE }
    if (filterDate) params.dt = filterDate
    if (filterCity) params.city = filterCity
    axios.get(`${API}/sim/trades`, { params }).then(r => {
      setTrades(r.data.trades)
      setTradeTotal(r.data.total)
    }).catch(() => {})
  }, [filterDate, filterCity, page])

  useEffect(() => { fetchStats(); fetchSummary() }, [])
  useEffect(() => { fetchTrades() }, [filterDate, filterCity, page])

  const runSim = async () => {
    setRunning(true)
    try {
      await axios.post(`${API}/sim/run?days_back=${daysBack}`)
      await axios.post(`${API}/sim/resolve`)
      fetchStats(); fetchSummary(); fetchTrades()
    } catch (e) { console.error(e) }
    setRunning(false)
  }

  const pnlColor = v => v > 0 ? '#4ade80' : v < 0 ? '#f87171' : '#94a3b8'
  const fmt = v => v != null ? (v >= 0 ? `+$${v.toFixed(2)}` : `-$${Math.abs(v).toFixed(2)}`) : '-'

  return (
    <div style={{ padding: '0 0 40px' }}>
      {/* 控制栏 */}
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: 20, flexWrap: 'wrap' }}>
        <label style={{ color: '#94a3b8', fontSize: 14 }}>回溯天数:</label>
        <input type="number" value={daysBack} onChange={e => setDaysBack(+e.target.value)}
          style={{ width: 60, padding: '6px 8px', borderRadius: 6, border: '1px solid #334155', background: '#1e293b', color: '#e2e8f0' }} />
        <button onClick={runSim} disabled={running}
          style={{ padding: '8px 20px', borderRadius: 8, border: 'none', background: running ? '#475569' : '#6366f1', color: '#fff', cursor: running ? 'wait' : 'pointer', fontWeight: 600 }}>
          {running ? '跑模拟盘中...' : `跑模拟盘 (${daysBack}天)`}
        </button>
        <span style={{ color: '#64748b', fontSize: 13 }}>每天自动跑 | 手续费: 2% taker + $0.001 gas</span>
      </div>

      {/* 总体统计 */}
      {stats && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 12, marginBottom: 24 }}>
          {[
            { label: '总交易', value: stats.total_trades },
            { label: '已结算', value: stats.resolved },
            { label: '胜/负', value: `${stats.wins}/${stats.losses}` },
            { label: '胜率', value: `${stats.win_rate}%`, color: stats.win_rate >= 50 ? '#4ade80' : '#f87171' },
            { label: '总投入', value: `$${stats.total_invested}` },
            { label: '手续费', value: `$${stats.total_fees?.toFixed(2)}` },
            { label: '毛利', value: fmt(stats.gross_pnl), color: pnlColor(stats.gross_pnl) },
            { label: '净利', value: fmt(stats.net_pnl), color: pnlColor(stats.net_pnl) },
            { label: 'ROI', value: `${stats.roi}%`, color: pnlColor(stats.roi) },
          ].map((s, i) => (
            <div key={i} style={{ background: '#1e293b', borderRadius: 10, padding: '14px 16px', textAlign: 'center' }}>
              <div style={{ color: '#64748b', fontSize: 12, marginBottom: 4 }}>{s.label}</div>
              <div style={{ color: s.color || '#e2e8f0', fontSize: 20, fontWeight: 700 }}>{s.value}</div>
            </div>
          ))}
        </div>
      )}

      {/* 按城市 */}
      {stats?.by_city && Object.keys(stats.by_city).length > 0 && (
        <div style={{ marginBottom: 24 }}>
          <h3 style={{ color: '#e2e8f0', fontSize: 15, marginBottom: 10 }}>按城市</h3>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 8 }}>
            {Object.entries(stats.by_city).sort((a, b) => b[1].net_pnl - a[1].net_pnl).map(([c, v]) => (
              <div key={c} style={{ background: '#1e293b', borderRadius: 8, padding: '10px 14px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', cursor: 'pointer', border: filterCity === c ? '1px solid #6366f1' : '1px solid transparent' }}
                onClick={() => setFilterCity(filterCity === c ? '' : c)}>
                <div>
                  <div style={{ color: '#e2e8f0', fontWeight: 600, fontSize: 14 }}>{c}</div>
                  <div style={{ color: '#64748b', fontSize: 12 }}>{v.trades}笔 胜率{v.win_rate}%</div>
                </div>
                <div style={{ color: pnlColor(v.net_pnl), fontWeight: 700, fontSize: 15 }}>{fmt(v.net_pnl)}</div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* 每日汇总 */}
      {summary.length > 0 && (
        <div style={{ marginBottom: 24 }}>
          <h3 style={{ color: '#e2e8f0', fontSize: 15, marginBottom: 10 }}>每日汇总</h3>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 13 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #334155' }}>
                  {['日期', '交易', '结算', '胜/负', '胜率', '投入', '手续费', '毛利', '净利', 'ROI', '累计'].map(h => (
                    <th key={h} style={{ padding: '8px 10px', color: '#64748b', fontWeight: 500, textAlign: 'right', whiteSpace: 'nowrap' }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {summary.map(s => (
                  <tr key={s.date} style={{ borderBottom: '1px solid #1e293b', cursor: 'pointer', background: filterDate === s.date ? '#1e293b' : 'transparent' }}
                    onClick={() => setFilterDate(filterDate === s.date ? '' : s.date)}>
                    <td style={{ padding: '8px 10px', color: '#e2e8f0', fontWeight: 500 }}>{s.date}</td>
                    <td style={{ textAlign: 'right', color: '#e2e8f0' }}>{s.total_trades}</td>
                    <td style={{ textAlign: 'right', color: '#94a3b8' }}>{s.resolved}</td>
                    <td style={{ textAlign: 'right', color: '#e2e8f0' }}>{s.wins}/{s.losses}</td>
                    <td style={{ textAlign: 'right', color: s.win_rate >= 50 ? '#4ade80' : '#f87171' }}>{s.win_rate}%</td>
                    <td style={{ textAlign: 'right', color: '#94a3b8' }}>${s.invested}</td>
                    <td style={{ textAlign: 'right', color: '#94a3b8' }}>${s.fees?.toFixed(2)}</td>
                    <td style={{ textAlign: 'right', color: pnlColor(s.gross_pnl) }}>{fmt(s.gross_pnl)}</td>
                    <td style={{ textAlign: 'right', color: pnlColor(s.net_pnl), fontWeight: 600 }}>{fmt(s.net_pnl)}</td>
                    <td style={{ textAlign: 'right', color: pnlColor(s.roi) }}>{s.roi}%</td>
                    <td style={{ textAlign: 'right', color: pnlColor(s.cumulative_pnl), fontWeight: 600 }}>{fmt(s.cumulative_pnl)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* 交易明细 */}
      <div>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
          <h3 style={{ color: '#e2e8f0', fontSize: 15, margin: 0 }}>
            交易明细 {filterDate && `(${filterDate})`} {filterCity && `(${filterCity})`}
            <span style={{ color: '#64748b', fontWeight: 400, marginLeft: 8 }}>{tradeTotal} 笔</span>
          </h3>
          <div style={{ display: 'flex', gap: 8 }}>
            {(filterDate || filterCity) && (
              <button onClick={() => { setFilterDate(''); setFilterCity(''); setPage(0) }}
                style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid #475569', background: 'transparent', color: '#94a3b8', cursor: 'pointer', fontSize: 12 }}>
                清除筛选
              </button>
            )}
            <button disabled={page === 0} onClick={() => setPage(p => p - 1)}
              style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid #334155', background: '#1e293b', color: '#e2e8f0', cursor: 'pointer' }}>上一页</button>
            <span style={{ color: '#64748b', fontSize: 13, lineHeight: '28px' }}>{page + 1}/{Math.ceil(tradeTotal / PAGE_SIZE) || 1}</span>
            <button disabled={(page + 1) * PAGE_SIZE >= tradeTotal} onClick={() => setPage(p => p + 1)}
              style={{ padding: '4px 12px', borderRadius: 6, border: '1px solid #334155', background: '#1e293b', color: '#e2e8f0', cursor: 'pointer' }}>下一页</button>
          </div>
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 12 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #334155' }}>
                {['日期', '城市', '类型', '方向', '价格', '阈值°C', '模型°C', '实际°C', '手续费', '净利', '结果'].map(h => (
                  <th key={h} style={{ padding: '6px 8px', color: '#64748b', fontWeight: 500, textAlign: 'right', whiteSpace: 'nowrap' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {trades.map(t => (
                <tr key={t.id} style={{ borderBottom: '1px solid #1e293b' }}>
                  <td style={{ padding: '6px 8px', color: '#94a3b8' }}>{t.date}</td>
                  <td style={{ padding: '6px 8px', color: '#e2e8f0', fontWeight: 500 }}>{t.city}</td>
                  <td style={{ padding: '6px 8px', color: '#94a3b8' }}>{t.market_type}</td>
                  <td style={{ padding: '6px 8px', color: t.action === 'BUY_YES' ? '#4ade80' : '#f87171' }}>{t.action}</td>
                  <td style={{ textAlign: 'right', color: '#e2e8f0' }}>{(t.market_price * 100).toFixed(1)}¢</td>
                  <td style={{ textAlign: 'right', color: '#94a3b8' }}>{t.threshold_c?.toFixed(1)}</td>
                  <td style={{ textAlign: 'right', color: '#e2e8f0' }}>{t.model_temp?.toFixed(1)}</td>
                  <td style={{ textAlign: 'right', color: '#e2e8f0' }}>{t.actual_temp?.toFixed(1) || '-'}</td>
                  <td style={{ textAlign: 'right', color: '#94a3b8' }}>${t.fee?.toFixed(3)}</td>
                  <td style={{ textAlign: 'right', color: pnlColor(t.net_pnl), fontWeight: 600 }}>{t.net_pnl != null ? fmt(t.net_pnl) : '-'}</td>
                  <td style={{ textAlign: 'center' }}>
                    {t.resolved ? (t.win ? '✅' : '❌') : '⏳'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
