import React, { useState, useEffect, useCallback } from 'react'
import axios from 'axios'

const SIGNAL_COLORS = {
  BUY_HIGH: { bg: 'rgba(102,126,234,0.15)', border: '#667eea', text: '#667eea', label: 'BUY OVER' },
  BUY_LOW: { bg: 'rgba(240,147,251,0.15)', border: '#f093fb', text: '#f093fb', label: 'BUY UNDER' },
  HOLD: { bg: 'rgba(255,255,255,0.04)', border: '#555', text: '#888', label: 'HOLD' },
}

const card = {
  background: 'rgba(255,255,255,0.04)', borderRadius: 12, padding: 24,
  border: '1px solid rgba(255,255,255,0.08)', marginBottom: 20,
}

const STATUS_COLORS = {
  live: '#667eea',
  matched: '#aed581',
  delayed: '#ffb74d',
  skipped: '#888',
  PENDING: '#81d4fa',
  WIN: '#aed581',
  LOSS: '#ef5350',
  SKIPPED: '#666',
}

export default function TradingSignals() {
  const [signals, setSignals] = useState(null)
  const [history, setHistory] = useState([])
  const [stats, setStats] = useState(null)
  const [traderStatus, setTraderStatus] = useState(null)
  const [tradeHistory, setTradeHistory] = useState([])
  const [tradeStats, setTradeStats] = useState(null)
  const [scheduler, setScheduler] = useState(null)
  const [targetDate, setTargetDate] = useState(() => {
    const d = new Date()
    d.setDate(d.getDate() + 1)
    return d.toISOString().slice(0, 10)
  })
  const [loading, setLoading] = useState(false)
  const [executing, setExecuting] = useState(false)
  const [execResult, setExecResult] = useState(null)
  const [tab, setTab] = useState('live')

  const fetchSignals = useCallback(async () => {
    setLoading(true)
    try {
      const r = await axios.post('/api/scheduler/trigger')
      setSignals(r.data)
    } catch {
      try {
        const r = await axios.get('/api/signals', { params: { dt: targetDate } })
        setSignals(r.data)
      } catch {}
    } finally { setLoading(false) }
  }, [targetDate])

  const fetchHistory = useCallback(async () => {
    try {
      const r = await axios.get('/api/signals/history', { params: { limit: 100 } })
      setHistory(r.data.signals)
    } catch {}
  }, [])

  const fetchStats = useCallback(async () => {
    try {
      const r = await axios.get('/api/signals/stats')
      setStats(r.data)
    } catch {}
  }, [])

  const fetchTraderStatus = useCallback(async () => {
    try {
      const r = await axios.get('/api/trade/status')
      setTraderStatus(r.data)
    } catch {}
  }, [])

  const fetchTradeHistory = useCallback(async () => {
    try {
      const r = await axios.get('/api/trade/history', { params: { limit: 100 } })
      setTradeHistory(r.data.trades)
    } catch {}
  }, [])

  const fetchTradeStats = useCallback(async () => {
    try {
      const r = await axios.get('/api/trade/stats')
      setTradeStats(r.data)
    } catch {}
  }, [])

  const fetchScheduler = useCallback(async () => {
    try {
      const r = await axios.get('/api/scheduler/status')
      setScheduler(r.data)
    } catch {}
  }, [])

  useEffect(() => { fetchSignals() }, [fetchSignals])
  useEffect(() => {
    fetchHistory(); fetchStats()
    fetchTraderStatus(); fetchTradeHistory(); fetchTradeStats()
    fetchScheduler()
    const iv = setInterval(fetchScheduler, 60000)
    return () => clearInterval(iv)
  }, [])

  const executeAutoTrade = async () => {
    setExecuting(true)
    setExecResult(null)
    try {
      const r = await axios.post('/api/trade/execute', null, { params: { dt: targetDate } })
      setExecResult(r.data)
      fetchTradeHistory()
      fetchTradeStats()
      fetchStats()
    } catch (e) {
      setExecResult({ error: e.response?.data?.detail || e.message })
    } finally { setExecuting(false) }
  }

  const confColor = (c) => {
    if (c >= 70) return '#aed581'
    if (c >= 50) return '#ffb74d'
    if (c >= 30) return '#81d4fa'
    return '#888'
  }

  const pillStyle = (active) => ({
    padding: '10px 28px', border: 'none', cursor: 'pointer',
    fontFamily: 'inherit', fontSize: '0.92rem', fontWeight: 600,
    transition: 'all 0.25s',
    background: active ? 'linear-gradient(135deg, #667eea, #764ba2)' : 'transparent',
    color: active ? '#fff' : '#999',
  })

  const pillContainer = {
    display: 'inline-flex', borderRadius: 30, overflow: 'hidden',
    border: '1px solid rgba(255,255,255,0.12)',
    background: 'rgba(255,255,255,0.04)', marginBottom: 24,
  }

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'center' }}>
        <div style={pillContainer}>
          <button style={pillStyle(tab === 'live')} onClick={() => setTab('live')}>实时信号</button>
          <button style={pillStyle(tab === 'trades')} onClick={() => setTab('trades')}>自动交易</button>
          <button style={pillStyle(tab === 'history')} onClick={() => setTab('history')}>信号记录</button>
        </div>
      </div>

      {tab === 'live' && (
        <LiveSignals
          signals={signals} stats={stats} loading={loading}
          targetDate={targetDate} setTargetDate={setTargetDate}
          onRefresh={() => { fetchSignals(); fetchStats(); fetchScheduler() }}
          confColor={confColor}
          traderStatus={traderStatus}
          executing={executing}
          execResult={execResult}
          onExecute={executeAutoTrade}
          scheduler={scheduler}
        />
      )}
      {tab === 'trades' && (
        <TradesPanel
          traderStatus={traderStatus}
          tradeHistory={tradeHistory}
          tradeStats={tradeStats}
          onRefresh={() => { fetchTradeHistory(); fetchTradeStats(); fetchTraderStatus() }}
          confColor={confColor}
        />
      )}
      {tab === 'history' && (
        <SignalHistory history={history} stats={stats} confColor={confColor} onRefresh={() => { fetchHistory(); fetchStats() }} />
      )}
    </div>
  )
}

function LiveSignals({ signals, stats, loading, targetDate, setTargetDate, onRefresh, confColor, traderStatus, executing, execResult, onExecute, scheduler }) {
  const best = signals?.best_pick

  const fmtTime = (iso) => {
    if (!iso) return '-'
    try {
      const d = new Date(iso)
      return d.toLocaleString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
    } catch { return iso }
  }

  const fmtCountdown = (iso) => {
    if (!iso) return '-'
    try {
      const diff = new Date(iso) - new Date()
      if (diff <= 0) return '即将执行'
      const h = Math.floor(diff / 3600000)
      const m = Math.floor((diff % 3600000) / 60000)
      return h > 0 ? `${h}h ${m}m` : `${m}m`
    } catch { return '-' }
  }

  return (
    <>
      {/* Scheduler + Strategy status bar */}
      {scheduler && (
        <div style={{
          padding: '12px 16px', borderRadius: 10, marginBottom: 16,
          background: 'linear-gradient(135deg, rgba(102,126,234,0.08), rgba(118,75,162,0.06))',
          border: '1px solid rgba(102,126,234,0.15)',
        }}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: 8 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{
                width: 8, height: 8, borderRadius: '50%', display: 'inline-block',
                background: scheduler.is_running ? '#ffb74d' : '#aed581',
                boxShadow: scheduler.is_running ? '0 0 6px rgba(255,183,77,0.5)' : '0 0 6px rgba(174,213,129,0.4)',
              }}/>
              <span style={{ color: '#bbb', fontSize: '0.78rem', fontWeight: 600 }}>
                {scheduler.is_running ? '正在生成信号 & 自动下单...' : `自动交易 · 每 ${scheduler.interval_hours}h · 策略 B「多城分散」`}
              </span>
            </div>
            <div style={{ display: 'flex', gap: 14, fontSize: '0.72rem', color: '#999', flexWrap: 'wrap' }}>
              <span>周期: {scheduler.total_runs}</span>
              <span>上次: {fmtTime(scheduler.last_run)}</span>
              <span style={{ color: '#81d4fa' }}>下次: {fmtCountdown(scheduler.next_run)}</span>
            </div>
          </div>
          {scheduler.last_result && !scheduler.last_result.error && (
            <div style={{
              marginTop: 8, display: 'flex', gap: 16, fontSize: '0.72rem', color: '#bbb',
              padding: '6px 10px', borderRadius: 6, background: 'rgba(0,0,0,0.15)', flexWrap: 'wrap',
            }}>
              <span>{scheduler.last_result.total} 信号</span>
              <span style={{ color: '#667eea' }}>{scheduler.last_result.actionable} 可操作</span>
              {scheduler.last_result.trades_executed != null && (
                <span style={{ color: '#aed581' }}>{scheduler.last_result.trades_executed} 已下单</span>
              )}
              {scheduler.last_result.trades_skipped != null && scheduler.last_result.trades_skipped > 0 && (
                <span style={{ color: '#888' }}>{scheduler.last_result.trades_skipped} 跳过</span>
              )}
              {scheduler.last_result.budget != null && (
                <span style={{ color: '#ffb74d' }}>日预算: ${scheduler.last_result.budget}</span>
              )}
            </div>
          )}
          {scheduler.last_result?.error && (
            <div style={{ marginTop: 6, color: '#ef5350', fontSize: '0.72rem' }}>
              错误: {scheduler.last_result.error}
            </div>
          )}
        </div>
      )}

      {/* Stats bar */}
      {stats && (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: 12, marginBottom: 20 }}>
          {[
            { label: '总信号数', value: stats.total_signals, color: '#667eea' },
            { label: '已结算', value: stats.resolved, color: '#81d4fa' },
            { label: '胜率', value: `${stats.win_rate}%`, color: stats.win_rate >= 50 ? '#aed581' : '#ffb74d' },
            { label: '模拟盈亏', value: `$${stats.total_pnl}`, color: stats.total_pnl >= 0 ? '#aed581' : '#ef5350' },
            { label: '待结算', value: stats.pending, color: '#888' },
          ].map(s => (
            <div key={s.label} style={{
              background: 'rgba(255,255,255,0.04)', borderRadius: 10, padding: '14px 16px',
              border: '1px solid rgba(255,255,255,0.06)', textAlign: 'center',
            }}>
              <div style={{ color: '#888', fontSize: '0.72rem', marginBottom: 4 }}>{s.label}</div>
              <div style={{ color: s.color, fontSize: '1.3rem', fontWeight: 700 }}>{s.value}</div>
            </div>
          ))}
        </div>
      )}

      {/* Controls + Auto trade */}
      <div style={{ ...card }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <h3 style={{ color: '#ccc', margin: 0, fontSize: '1rem' }}>Polymarket 交易信号</h3>
            <p style={{ color: '#888', fontSize: '0.8rem', margin: '4px 0 0' }}>
              基于模型预测 vs Polymarket 共识价差，自动生成并执行交易
            </p>
          </div>
          <div style={{ display: 'flex', gap: 10, alignItems: 'center', flexWrap: 'wrap' }}>
            <input type="date" value={targetDate} onChange={e => setTargetDate(e.target.value)} style={{
              padding: '7px 12px', borderRadius: 8, border: '1px solid rgba(255,255,255,0.15)',
              background: 'rgba(255,255,255,0.06)', color: '#ddd', fontSize: '0.85rem', fontFamily: 'inherit',
            }} />
            <button className="btn btn-primary" onClick={onRefresh} disabled={loading} style={{ fontSize: '0.82rem', padding: '7px 18px' }}>
              {loading ? '分析中...' : '生成信号'}
            </button>
            <button onClick={onExecute} disabled={executing || !traderStatus?.initialized} style={{
              fontSize: '0.82rem', padding: '7px 18px', borderRadius: 8, cursor: 'pointer',
              fontFamily: 'inherit', fontWeight: 600, border: 'none',
              background: traderStatus?.initialized
                ? 'linear-gradient(135deg, #e53935, #d32f2f)'
                : 'rgba(255,255,255,0.08)',
              color: traderStatus?.initialized ? '#fff' : '#666',
              opacity: executing ? 0.6 : 1,
            }}>
              {executing ? '下单中...' : '执行交易'}
            </button>
          </div>
        </div>

        {/* Trader status indicator */}
        {traderStatus && (
          <div style={{
            marginTop: 14, padding: '10px 14px', borderRadius: 8,
            background: traderStatus.initialized ? 'rgba(174,213,129,0.08)' : 'rgba(239,83,80,0.08)',
            border: `1px solid ${traderStatus.initialized ? 'rgba(174,213,129,0.2)' : 'rgba(239,83,80,0.2)'}`,
            display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8,
          }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
              <span style={{
                width: 8, height: 8, borderRadius: '50%', display: 'inline-block',
                background: traderStatus.initialized ? '#aed581' : '#ef5350',
              }}/>
              <span style={{ color: traderStatus.initialized ? '#aed581' : '#ef5350', fontSize: '0.8rem', fontWeight: 600 }}>
                {traderStatus.initialized ? '交易引擎就绪' : `引擎离线: ${traderStatus.error}`}
              </span>
            </div>
            {traderStatus.initialized && (
              <div style={{ display: 'flex', gap: 16, fontSize: '0.75rem', color: '#999' }}>
                <span>钱包: {traderStatus.wallet_address?.slice(0, 6)}...{traderStatus.wallet_address?.slice(-4)}</span>
                <span>余额: {traderStatus.usdc_balance != null ? `$${traderStatus.usdc_balance}` : '查询中...'}</span>
                <span>日预算: ${traderStatus.daily_budget}</span>
              </div>
            )}
          </div>
        )}

        {/* Execution result */}
        {execResult && (
          <div style={{
            marginTop: 12, padding: '12px 14px', borderRadius: 8,
            background: execResult.error ? 'rgba(239,83,80,0.1)' : 'rgba(102,126,234,0.1)',
            border: `1px solid ${execResult.error ? 'rgba(239,83,80,0.25)' : 'rgba(102,126,234,0.25)'}`,
          }}>
            {execResult.error ? (
              <div style={{ color: '#ef5350', fontSize: '0.82rem' }}>交易失败: {execResult.error}</div>
            ) : (
              <div>
                <div style={{ color: '#667eea', fontSize: '0.85rem', fontWeight: 600, marginBottom: 6 }}>
                  交易执行完成 — {execResult.date}
                </div>
                <div style={{ display: 'flex', gap: 20, fontSize: '0.78rem', color: '#bbb' }}>
                  <span>信号数: {execResult.total_signals}</span>
                  <span style={{ color: '#aed581' }}>已下单: {execResult.executed}</span>
                  <span>跳过: {execResult.skipped}</span>
                  <span>已用预算: ${execResult.budget_spent?.toFixed(2)}</span>
                </div>
                {execResult.results?.filter(r => r.trade_placed).map((r, i) => (
                  <div key={i} style={{
                    marginTop: 8, padding: '6px 10px', borderRadius: 6,
                    background: 'rgba(174,213,129,0.08)', fontSize: '0.75rem', color: '#aed581',
                  }}>
                    {r.city} — {r.market_question?.slice(0, 60)}... | ${r.order_result?.amount_usd} @ {r.order_result?.price}
                  </div>
                ))}
                {execResult.results?.filter(r => r.skip_reason).map((r, i) => (
                  <div key={`skip-${i}`} style={{
                    marginTop: 4, padding: '4px 10px', borderRadius: 6,
                    fontSize: '0.7rem', color: '#888',
                  }}>
                    {r.city}: {r.skip_reason}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Best pick highlight */}
      {best && (
        <div style={{
          background: 'linear-gradient(135deg, rgba(102,126,234,0.12), rgba(118,75,162,0.1))',
          borderRadius: 14, padding: 24,
          border: '2px solid rgba(102,126,234,0.3)', marginBottom: 24,
        }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 12 }}>
            <span style={{
              padding: '3px 12px', borderRadius: 20, fontSize: '0.75rem', fontWeight: 700,
              background: 'linear-gradient(135deg, #667eea, #764ba2)', color: '#fff',
            }}>TOP PICK</span>
            <span style={{ color: '#ccc', fontSize: '0.9rem', fontWeight: 600 }}>{best.city_name} ({best.city_name_en})</span>
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 16 }}>
            <div>
              <div style={{ color: '#888', fontSize: '0.72rem' }}>信号</div>
              <div style={{ color: SIGNAL_COLORS[best.signal_type]?.text || '#fff', fontSize: '1.2rem', fontWeight: 700 }}>
                {SIGNAL_COLORS[best.signal_type]?.label || best.signal_type}
              </div>
            </div>
            <div>
              <div style={{ color: '#888', fontSize: '0.72rem' }}>模型预测</div>
              <div style={{ color: '#f093fb', fontSize: '1.2rem', fontWeight: 700 }}>{best.model_temp}°C</div>
            </div>
            <div>
              <div style={{ color: '#888', fontSize: '0.72rem' }}>PM 共识</div>
              <div style={{ color: '#667eea', fontSize: '1.2rem', fontWeight: 700 }}>{best.polymarket_temp}°C</div>
            </div>
            <div>
              <div style={{ color: '#888', fontSize: '0.72rem' }}>价差</div>
              <div style={{ color: best.spread > 0 ? '#aed581' : '#ef5350', fontSize: '1.2rem', fontWeight: 700 }}>
                {best.spread > 0 ? '+' : ''}{best.spread}°C
              </div>
            </div>
            <div>
              <div style={{ color: '#888', fontSize: '0.72rem' }}>信心度</div>
              <div style={{ color: confColor(best.confidence), fontSize: '1.2rem', fontWeight: 700 }}>{best.confidence}%</div>
            </div>
            <div>
              <div style={{ color: '#888', fontSize: '0.72rem' }}>模型胜率</div>
              <div style={{ color: '#81d4fa', fontSize: '1.2rem', fontWeight: 700 }}>{best.cv_win_rate}%</div>
            </div>
          </div>
          <div style={{ marginTop: 12, padding: '10px 14px', background: 'rgba(0,0,0,0.2)', borderRadius: 8, fontSize: '0.8rem', color: '#aaa', lineHeight: 1.6 }}>
            {best.reasoning}
          </div>
        </div>
      )}

      {/* All signals table */}
      {signals && (
        <div style={{
          background: 'rgba(255,255,255,0.03)', borderRadius: 12,
          border: '1px solid rgba(255,255,255,0.06)', overflow: 'hidden',
        }}>
          <div style={{ padding: '14px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h4 style={{ color: '#ccc', margin: 0, fontSize: '0.95rem' }}>全部城市信号 — {signals.date}</h4>
            <span style={{ color: '#888', fontSize: '0.78rem' }}>
              {signals.actionable} 个可操作 / {signals.total} 个城市
            </span>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 700 }}>
              <thead>
                <tr>
                  {['城市', '信号', '模型 °C', 'PM 共识 °C', '价差', '信心度', '模型胜率', '分析'].map(h => (
                    <th key={h} style={{
                      padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.08)',
                      color: '#888', fontWeight: 600, fontSize: '0.75rem', textAlign: 'left',
                      background: '#1a1740',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {signals.signals.map(s => {
                  const sc = SIGNAL_COLORS[s.signal_type] || SIGNAL_COLORS.HOLD
                  return (
                    <tr key={s.city}
                      style={{ transition: 'background 0.15s' }}
                      onMouseEnter={e => e.currentTarget.style.background = 'rgba(255,255,255,0.03)'}
                      onMouseLeave={e => e.currentTarget.style.background = 'transparent'}>
                      <td style={td}>
                        <div style={{ fontWeight: 600, color: '#ddd' }}>{s.city_name}</div>
                        <div style={{ fontSize: '0.65rem', color: '#555' }}>{s.city_name_en}</div>
                      </td>
                      <td style={td}>
                        <span style={{
                          padding: '3px 10px', borderRadius: 6, fontSize: '0.72rem', fontWeight: 700,
                          background: sc.bg, color: sc.text, border: `1px solid ${sc.border}`,
                        }}>
                          {sc.label}
                        </span>
                      </td>
                      <td style={{ ...td, color: '#f093fb', fontWeight: 600 }}>{s.model_temp}</td>
                      <td style={{ ...td, color: '#667eea', fontWeight: 600 }}>{s.polymarket_temp}</td>
                      <td style={{
                        ...td, fontWeight: 700,
                        color: Math.abs(s.spread) >= 2 ? (s.spread > 0 ? '#aed581' : '#ef5350') : '#888',
                      }}>
                        {s.spread > 0 ? '+' : ''}{s.spread}°C
                      </td>
                      <td style={td}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                          <div style={{
                            width: 40, height: 6, borderRadius: 3,
                            background: 'rgba(255,255,255,0.1)', overflow: 'hidden',
                          }}>
                            <div style={{
                              width: `${s.confidence}%`, height: '100%', borderRadius: 3,
                              background: confColor(s.confidence),
                            }} />
                          </div>
                          <span style={{ color: confColor(s.confidence), fontSize: '0.8rem', fontWeight: 600 }}>
                            {s.confidence}%
                          </span>
                        </div>
                      </td>
                      <td style={{ ...td, color: '#81d4fa', fontSize: '0.8rem' }}>{s.cv_win_rate}%</td>
                      <td style={{ ...td, color: '#999', fontSize: '0.72rem', maxWidth: 250 }}>
                        {s.reasoning?.split(' | ').slice(0, 2).join(' · ')}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {!signals && !loading && (
        <div style={{ textAlign: 'center', padding: '60px 20px', color: '#666' }}>
          选择日期并点击「生成信号」查看交易建议
        </div>
      )}
    </>
  )
}


function TradesPanel({ traderStatus, tradeHistory, tradeStats, onRefresh, confColor }) {
  return (
    <>
      {/* Trader status card */}
      <div style={{
        ...card,
        background: traderStatus?.initialized
          ? 'linear-gradient(135deg, rgba(174,213,129,0.06), rgba(102,126,234,0.06))'
          : 'linear-gradient(135deg, rgba(239,83,80,0.06), rgba(255,183,77,0.06))',
        border: `1px solid ${traderStatus?.initialized ? 'rgba(174,213,129,0.15)' : 'rgba(239,83,80,0.15)'}`,
      }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
          <div>
            <h3 style={{ color: '#ccc', margin: 0, fontSize: '1rem', display: 'flex', alignItems: 'center', gap: 10 }}>
              <span style={{
                width: 10, height: 10, borderRadius: '50%', display: 'inline-block',
                background: traderStatus?.initialized ? '#aed581' : '#ef5350',
                boxShadow: traderStatus?.initialized ? '0 0 8px rgba(174,213,129,0.5)' : 'none',
              }}/>
              Polymarket 自动交易引擎
            </h3>
            {traderStatus?.initialized ? (
              <div style={{ marginTop: 10 }}>
                <div style={{ display: 'flex', gap: 20, fontSize: '0.82rem', color: '#bbb', flexWrap: 'wrap' }}>
                  <div>
                    <span style={{ color: '#888' }}>钱包: </span>
                    <span style={{ fontFamily: 'monospace', color: '#667eea' }}>
                      {traderStatus.wallet_address?.slice(0, 8)}...{traderStatus.wallet_address?.slice(-6)}
                    </span>
                  </div>
                  <div>
                    <span style={{ color: '#888' }}>USDC 余额: </span>
                    <span style={{ color: '#aed581', fontWeight: 700 }}>
                      {traderStatus.usdc_balance != null ? `$${traderStatus.usdc_balance}` : '...'}
                    </span>
                  </div>
                  <div>
                    <span style={{ color: '#888' }}>日预算: </span>
                    <span style={{ color: '#ffb74d', fontWeight: 600 }}>
                      ${traderStatus.daily_budget}
                      {traderStatus.daily_budget > traderStatus.daily_budget_base && (
                        <span style={{ color: '#aed581', fontSize: '0.7rem' }}> (含盈利)</span>
                      )}
                    </span>
                  </div>
                  <div>
                    <span style={{ color: '#888' }}>今日已用: </span>
                    <span style={{ color: '#81d4fa' }}>${traderStatus.budget_spent_today ?? 0}</span>
                  </div>
                  <div>
                    <span style={{ color: '#888' }}>剩余: </span>
                    <span style={{ color: traderStatus.budget_remaining > 0 ? '#aed581' : '#ef5350' }}>
                      ${traderStatus.budget_remaining ?? 0}
                    </span>
                  </div>
                </div>
                <div style={{
                  marginTop: 8, display: 'flex', gap: 16, fontSize: '0.72rem', color: '#999',
                  padding: '6px 10px', borderRadius: 6, background: 'rgba(0,0,0,0.12)',
                }}>
                  <span>策略: <b style={{ color: '#667eea' }}>{traderStatus.strategy_name || '多城分散'}</b></span>
                  <span>信心≥{traderStatus.min_confidence || 50}%</span>
                  <span>价差≥{traderStatus.min_spread || 1.5}°C</span>
                  <span>上限 {traderStatus.max_trades_per_day || 5} 笔/天</span>
                  <span>单笔≤${traderStatus.max_single_trade}</span>
                </div>
              </div>
            ) : (
              <div style={{ marginTop: 8, color: '#ef5350', fontSize: '0.82rem' }}>
                {traderStatus?.error || '交易引擎未连接'}
              </div>
            )}
          </div>
          <button className="btn btn-secondary" onClick={onRefresh} style={{ fontSize: '0.78rem', padding: '6px 16px' }}>
            刷新
          </button>
        </div>
      </div>

      {/* Trade stats */}
      {tradeStats && (
        <div style={{
          display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))',
          gap: 12, marginBottom: 20,
        }}>
          {[
            { label: '总交易', value: tradeStats.total_trades, color: '#667eea' },
            { label: '待结算', value: tradeStats.pending, color: '#81d4fa' },
            { label: '已结算', value: tradeStats.resolved, color: '#aed581' },
            { label: '胜率', value: `${tradeStats.win_rate}%`, color: tradeStats.win_rate >= 50 ? '#aed581' : '#ef5350' },
            { label: '总投入', value: `$${tradeStats.total_invested}`, color: '#ffb74d' },
            { label: '收益', value: `$${tradeStats.total_pnl}`, color: tradeStats.total_pnl >= 0 ? '#aed581' : '#ef5350' },
            { label: 'ROI', value: `${tradeStats.roi}%`, color: tradeStats.roi >= 0 ? '#aed581' : '#ef5350' },
          ].map(s => (
            <div key={s.label} style={{
              background: 'rgba(255,255,255,0.04)', borderRadius: 10, padding: '12px 14px',
              border: '1px solid rgba(255,255,255,0.06)', textAlign: 'center',
            }}>
              <div style={{ color: '#888', fontSize: '0.7rem', marginBottom: 4 }}>{s.label}</div>
              <div style={{ color: s.color, fontSize: '1.2rem', fontWeight: 700 }}>{s.value}</div>
            </div>
          ))}
        </div>
      )}

      {/* Trade history table */}
      <div style={{
        background: 'rgba(255,255,255,0.03)', borderRadius: 12,
        border: '1px solid rgba(255,255,255,0.06)', overflow: 'hidden',
      }}>
        <div style={{
          padding: '14px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        }}>
          <h4 style={{ color: '#ccc', margin: 0, fontSize: '0.95rem' }}>交易记录</h4>
          <span style={{ color: '#888', fontSize: '0.75rem' }}>
            {tradeHistory.length} 条记录
          </span>
        </div>
        <div style={{ overflowX: 'auto', maxHeight: 500 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 800 }}>
            <thead style={{ position: 'sticky', top: 0, background: '#141425' }}>
              <tr>
                {['时间', '城市', '方向', '市场', '结果', '价格', '数量', '金额', '信心', '状态'].map(h => (
                  <th key={h} style={{
                    padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.08)',
                    color: '#888', fontWeight: 600, fontSize: '0.72rem', textAlign: 'left',
                  }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tradeHistory.length === 0 && (
                <tr><td colSpan={10} style={{ ...td, textAlign: 'center', color: '#666', padding: 40 }}>
                  暂无交易记录 — 点击「执行交易」开始自动交易
                </td></tr>
              )}
              {tradeHistory.map(t => (
                <tr key={t.id}>
                  <td style={{ ...td, color: '#999', fontSize: '0.75rem', whiteSpace: 'nowrap' }}>
                    {t.date}
                  </td>
                  <td style={{ ...td, color: '#ddd', fontWeight: 600, fontSize: '0.82rem' }}>{t.city}</td>
                  <td style={td}>
                    {t.direction && (
                      <span style={{
                        padding: '2px 8px', borderRadius: 4, fontSize: '0.68rem', fontWeight: 700,
                        background: t.direction === 'OVER' ? 'rgba(102,126,234,0.15)' : 'rgba(240,147,251,0.15)',
                        color: t.direction === 'OVER' ? '#667eea' : '#f093fb',
                      }}>{t.direction}</span>
                    )}
                  </td>
                  <td style={{ ...td, color: '#aaa', fontSize: '0.7rem', maxWidth: 200 }}>
                    {t.outcome || t.market_question?.slice(0, 40) || '-'}
                  </td>
                  <td style={td}>
                    <span style={{
                      color: STATUS_COLORS[t.result] || '#888',
                      fontWeight: 700, fontSize: '0.78rem',
                    }}>
                      {t.result || '-'}
                    </span>
                  </td>
                  <td style={{ ...td, color: '#bbb', fontSize: '0.8rem', fontFamily: 'monospace' }}>
                    {t.price ? `$${t.price.toFixed(2)}` : '-'}
                  </td>
                  <td style={{ ...td, color: '#bbb', fontSize: '0.8rem' }}>
                    {t.size?.toFixed(1) || '-'}
                  </td>
                  <td style={{ ...td, color: '#ffb74d', fontWeight: 600, fontSize: '0.8rem' }}>
                    {t.amount_usd ? `$${t.amount_usd.toFixed(2)}` : '-'}
                  </td>
                  <td style={td}>
                    {t.confidence != null && (
                      <span style={{ color: confColor(t.confidence), fontSize: '0.78rem' }}>
                        {t.confidence}%
                      </span>
                    )}
                  </td>
                  <td style={td}>
                    {t.order_status === 'skipped' ? (
                      <span style={{ color: '#666', fontSize: '0.7rem' }} title={t.error_msg}>跳过</span>
                    ) : t.order_id ? (
                      <span style={{ color: STATUS_COLORS[t.order_status] || '#888', fontSize: '0.72rem' }}>
                        {t.order_status}
                      </span>
                    ) : t.error_msg ? (
                      <span style={{ color: '#ef5350', fontSize: '0.7rem' }} title={t.error_msg}>失败</span>
                    ) : (
                      <span style={{ color: '#666', fontSize: '0.7rem' }}>-</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}


function SignalHistory({ history, stats, confColor, onRefresh }) {
  return (
    <>
      {stats && (
        <div style={{
          ...card, display: 'grid',
          gridTemplateColumns: 'repeat(auto-fit, minmax(120px, 1fr))', gap: 16,
        }}>
          <div style={{ textAlign: 'center' }}>
            <div style={{ color: '#888', fontSize: '0.72rem' }}>累计信号</div>
            <div style={{ color: '#667eea', fontSize: '1.6rem', fontWeight: 700 }}>{stats.total_signals}</div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ color: '#888', fontSize: '0.72rem' }}>已结算</div>
            <div style={{ color: '#81d4fa', fontSize: '1.6rem', fontWeight: 700 }}>{stats.resolved}</div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ color: '#888', fontSize: '0.72rem' }}>胜率</div>
            <div style={{ color: stats.win_rate >= 50 ? '#aed581' : '#ffb74d', fontSize: '1.6rem', fontWeight: 700 }}>
              {stats.win_rate}%
            </div>
          </div>
          <div style={{ textAlign: 'center' }}>
            <div style={{ color: '#888', fontSize: '0.72rem' }}>模拟盈亏</div>
            <div style={{ color: stats.total_pnl >= 0 ? '#aed581' : '#ef5350', fontSize: '1.6rem', fontWeight: 700 }}>
              ${stats.total_pnl}
            </div>
          </div>
        </div>
      )}

      <div style={{
        background: 'rgba(255,255,255,0.03)', borderRadius: 12,
        border: '1px solid rgba(255,255,255,0.06)', overflow: 'hidden',
      }}>
        <div style={{ padding: '14px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <h4 style={{ color: '#ccc', margin: 0, fontSize: '0.95rem' }}>信号历史记录</h4>
          <button className="btn btn-secondary" onClick={onRefresh} style={{ fontSize: '0.78rem', padding: '5px 14px' }}>刷新</button>
        </div>
        <div style={{ overflowX: 'auto', maxHeight: 600 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 650 }}>
            <thead style={{ position: 'sticky', top: 0, background: '#141425' }}>
              <tr>
                {['日期', '城市', '信号', '模型', 'PM', '价差', '信心', '结果', '盈亏'].map(h => (
                  <th key={h} style={{
                    padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.08)',
                    color: '#888', fontWeight: 600, fontSize: '0.75rem', textAlign: 'left',
                  }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {history.length === 0 && (
                <tr><td colSpan={9} style={{ ...td, textAlign: 'center', color: '#666', padding: 40 }}>暂无信号记录</td></tr>
              )}
              {history.map(s => {
                const sc = SIGNAL_COLORS[s.signal_type] || SIGNAL_COLORS.HOLD
                return (
                  <tr key={s.id}>
                    <td style={{ ...td, color: '#bbb', fontSize: '0.8rem' }}>{s.date}</td>
                    <td style={{ ...td, color: '#ddd', fontWeight: 600, fontSize: '0.8rem' }}>{s.city}</td>
                    <td style={td}>
                      <span style={{
                        padding: '2px 8px', borderRadius: 4, fontSize: '0.68rem', fontWeight: 700,
                        background: sc.bg, color: sc.text,
                      }}>{sc.label}</span>
                    </td>
                    <td style={{ ...td, color: '#f093fb', fontSize: '0.8rem' }}>{s.model_temp}°</td>
                    <td style={{ ...td, color: '#667eea', fontSize: '0.8rem' }}>{s.polymarket_temp}°</td>
                    <td style={{ ...td, color: '#aaa', fontSize: '0.8rem' }}>{s.spread > 0 ? '+' : ''}{s.spread}°</td>
                    <td style={td}>
                      <span style={{ color: confColor(s.confidence), fontSize: '0.8rem', fontWeight: 600 }}>{s.confidence}%</span>
                    </td>
                    <td style={td}>
                      {s.result === 'WIN' && <span style={{ color: '#aed581', fontWeight: 700, fontSize: '0.8rem' }}>WIN</span>}
                      {s.result === 'LOSS' && <span style={{ color: '#ef5350', fontWeight: 700, fontSize: '0.8rem' }}>LOSS</span>}
                      {!s.result && <span style={{ color: '#666', fontSize: '0.75rem' }}>待结算</span>}
                    </td>
                    <td style={{
                      ...td, fontWeight: 700, fontSize: '0.8rem',
                      color: s.pnl > 0 ? '#aed581' : s.pnl < 0 ? '#ef5350' : '#666',
                    }}>
                      {s.pnl != null ? `${s.pnl > 0 ? '+' : ''}$${s.pnl}` : '-'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>
    </>
  )
}

const td = {
  padding: '10px 12px',
  borderBottom: '1px solid rgba(255,255,255,0.05)',
  fontSize: '0.85rem',
}
