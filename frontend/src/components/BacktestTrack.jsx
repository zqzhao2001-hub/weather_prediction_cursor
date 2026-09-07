import React, { useState, useEffect, useCallback, useRef } from 'react'
import axios from 'axios'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend,
  ResponsiveContainer, BarChart, Bar, ReferenceLine, Area, ComposedChart,
} from 'recharts'

const WU_API_BASE = 'https://api.weather.com/v1/location'
const WU_KEY = 'e1f10a1e78da46f5b10a1e78da96f525'

const CITY_WU = {
  seoul: { station: 'RKSI:9:KR', offset: 9 },
  nyc: { station: 'KLGA:9:US', offset: -5 },
  london: { station: 'EGLL:9:GB', offset: 0 },
  miami: { station: 'KMIA:9:US', offset: -5 },
  seattle: { station: 'KSEA:9:US', offset: -8 },
  ankara: { station: 'LTAC:9:TR', offset: 3 },
  tokyo: { station: 'RJTT:9:JP', offset: 9 },
  toronto: { station: 'CYYZ:9:CA', offset: -5 },
  paris: { station: 'LFPG:9:FR', offset: 1 },
  hongkong: { station: 'VHHH:9:HK', offset: 8 },
  shanghai: { station: 'ZSSS:9:CN', offset: 8 },
}

function aggregateWuDaily(observations, tzOffset) {
  const daily = {}
  for (const obs of observations) {
    const ts = obs.valid_time_gmt
    if (!ts || obs.temp == null) continue
    const dtUtc = new Date(ts * 1000)
    const dtLocal = new Date(dtUtc.getTime() + tzOffset * 3600 * 1000)
    const dayKey = dtLocal.toISOString().slice(0, 10)
    if (!daily[dayKey]) daily[dayKey] = { temps: [], humidity: [], wind: [] }
    daily[dayKey].temps.push(obs.temp)
    if (obs.rh != null) daily[dayKey].humidity.push(obs.rh)
    if (obs.wspd != null) daily[dayKey].wind.push(obs.wspd)
  }
  return Object.fromEntries(
    Object.entries(daily).map(([day, d]) => [day, {
      date: day,
      max_temp: Math.max(...d.temps),
      min_temp: Math.min(...d.temps),
      avg_humidity: d.humidity.length ? Math.round(d.humidity.reduce((a, b) => a + b) / d.humidity.length) : null,
      avg_wind: d.wind.length ? Math.round(d.wind.reduce((a, b) => a + b) / d.wind.length * 10) / 10 : null,
    }])
  )
}

const card = {
  background: 'rgba(255,255,255,0.04)', borderRadius: 12, padding: 24,
  border: '1px solid rgba(255,255,255,0.08)', marginBottom: 24,
}
const metricCard = (bg) => ({
  background: bg, borderRadius: 10, padding: '16px 20px', textAlign: 'center', minWidth: 120,
})

export default function BacktestTrack({ city = 'seoul' }) {
  const [mode, setMode] = useState('backtest')
  const [testDays, setTestDays] = useState(30)
  const [btLoading, setBtLoading] = useState(false)
  const [btResult, setBtResult] = useState(null)
  const [btError, setBtError] = useState('')

  const [rtData, setRtData] = useState(null)
  const [rtLoading, setRtLoading] = useState(false)
  const [wuLive, setWuLive] = useState(null)
  const [wuLoading, setWuLoading] = useState(false)
  const [autoRefresh, setAutoRefresh] = useState(false)
  const timerRef = useRef(null)

  useEffect(() => {
    setBtResult(null)
    setBtError('')
    setRtData(null)
    setWuLive(null)
  }, [city])

  useEffect(() => {
    if (mode === 'realtime') fetchRealtime()
  }, [mode, city])

  useEffect(() => {
    if (autoRefresh && mode === 'realtime') {
      timerRef.current = setInterval(() => {
        fetchRealtime()
        fetchWuLive()
      }, 60000)
      return () => clearInterval(timerRef.current)
    }
    return () => clearInterval(timerRef.current)
  }, [autoRefresh, mode, city])

  const runBacktest = async () => {
    setBtLoading(true)
    setBtError('')
    setBtResult(null)
    try {
      const r = await axios.get('/api/backtest', { params: { city, test_days: testDays }, timeout: 120000 })
      setBtResult(r.data)
    } catch (err) {
      setBtError(err.response?.data?.detail || err.message)
    } finally {
      setBtLoading(false)
    }
  }

  const fetchRealtime = async () => {
    setRtLoading(true)
    try {
      const r = await axios.get('/api/realtime-predictions', { params: { city } })
      setRtData(r.data)
    } catch {} finally { setRtLoading(false) }
  }

  const fetchWuLive = async () => {
    const wu = CITY_WU[city]
    if (!wu) return
    setWuLoading(true)
    try {
      const today = new Date()
      const todayStr = today.toISOString().slice(0, 10).replace(/-/g, '')
      const r = await axios.get(`${WU_API_BASE}/${wu.station}/observations/historical.json`, {
        params: { apiKey: WU_KEY, units: 'm', startDate: todayStr, endDate: todayStr },
        timeout: 15000,
      })
      const obs = r.data?.observations || []
      if (obs.length > 0) {
        const daily = aggregateWuDaily(obs, wu.offset)
        setWuLive(daily)
      }
    } catch {} finally { setWuLoading(false) }
  }

  const pillContainer = {
    display: 'inline-flex',
    borderRadius: 30, overflow: 'hidden',
    border: '1px solid rgba(255,255,255,0.12)',
    background: 'rgba(255,255,255,0.04)',
    marginBottom: 24,
  }
  const pillBtn = (active) => ({
    padding: '10px 32px',
    border: 'none',
    cursor: 'pointer',
    fontFamily: 'inherit',
    fontSize: '0.95rem',
    fontWeight: 600,
    transition: 'all 0.25s',
    background: active ? 'linear-gradient(135deg, #667eea, #764ba2)' : 'transparent',
    color: active ? '#fff' : '#999',
  })

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'center' }}>
        <div style={pillContainer}>
          <button style={pillBtn(mode === 'backtest')} onClick={() => setMode('backtest')}>回测验证</button>
          <button style={pillBtn(mode === 'realtime')} onClick={() => setMode('realtime')}>实时追踪</button>
        </div>
      </div>

      {mode === 'backtest' ? (
        <BacktestView
          city={city} testDays={testDays} setTestDays={setTestDays}
          loading={btLoading} result={btResult} error={btError} onRun={runBacktest}
        />
      ) : (
        <RealtimeView
          city={city} data={rtData} loading={rtLoading}
          wuLive={wuLive} wuLoading={wuLoading}
          onRefresh={() => { fetchRealtime(); fetchWuLive() }}
          onFetchWu={fetchWuLive}
          autoRefresh={autoRefresh} setAutoRefresh={setAutoRefresh}
        />
      )}
    </div>
  )
}

function BacktestView({ city, testDays, setTestDays, loading, result, error, onRun }) {
  const errorColor = (v) => {
    const abs = Math.abs(v)
    if (abs <= 1) return '#aed581'
    if (abs <= 2) return '#ffb74d'
    return '#ef5350'
  }

  return (
    <>
      <div style={card}>
        <h3 style={{ color: '#ccc', marginBottom: 6, fontSize: '1rem' }}>回测参数</h3>
        <p style={{ color: '#888', fontSize: '0.82rem', marginBottom: 16 }}>
          使用历史数据的最后 N 天作为测试集，前面的数据训练模型，模拟真实预测场景
        </p>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <label style={{ color: '#aaa', fontSize: '0.85rem' }}>测试天数</label>
          <select value={testDays} onChange={e => setTestDays(Number(e.target.value))} style={{
            padding: '8px 14px', borderRadius: 8, border: '1px solid rgba(255,255,255,0.15)',
            background: 'rgba(255,255,255,0.06)', color: '#ddd', fontSize: '0.9rem', fontFamily: 'inherit',
          }}>
            {[7, 14, 30, 60, 90, 120, 180].map(d => (
              <option key={d} value={d}>{d} 天</option>
            ))}
          </select>
          <button className="btn btn-primary" onClick={onRun} disabled={loading}>
            {loading ? '回测中...' : '开始回测'}
          </button>
        </div>
        {error && (
          <div style={{
            marginTop: 12, padding: '12px 16px', background: 'rgba(239,83,80,0.15)',
            borderRadius: 8, color: '#ef5350', fontSize: '0.9rem',
          }}>{error}</div>
        )}
      </div>

      {result && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: 14, marginBottom: 24 }}>
            <div style={metricCard('rgba(102,126,234,0.12)')}>
              <div style={{ color: '#888', fontSize: '0.75rem', marginBottom: 4 }}>MAE</div>
              <div style={{ color: '#667eea', fontSize: '1.6rem', fontWeight: 700 }}>{result.metrics.mae}°C</div>
            </div>
            <div style={metricCard('rgba(240,147,251,0.12)')}>
              <div style={{ color: '#888', fontSize: '0.75rem', marginBottom: 4 }}>RMSE</div>
              <div style={{ color: '#f093fb', fontSize: '1.6rem', fontWeight: 700 }}>{result.metrics.rmse}°C</div>
            </div>
            <div style={metricCard('rgba(174,213,129,0.12)')}>
              <div style={{ color: '#888', fontSize: '0.75rem', marginBottom: 4 }}>±1°C 准确率</div>
              <div style={{ color: '#aed581', fontSize: '1.6rem', fontWeight: 700 }}>{result.metrics.within_1c_pct}%</div>
              <div style={{ color: '#666', fontSize: '0.7rem' }}>{result.metrics.within_1c}/{result.test_days} 天</div>
            </div>
            <div style={metricCard('rgba(255,183,77,0.12)')}>
              <div style={{ color: '#888', fontSize: '0.75rem', marginBottom: 4 }}>±2°C 准确率</div>
              <div style={{ color: '#ffb74d', fontSize: '1.6rem', fontWeight: 700 }}>{result.metrics.within_2c_pct}%</div>
              <div style={{ color: '#666', fontSize: '0.7rem' }}>{result.metrics.within_2c}/{result.test_days} 天</div>
            </div>
            <div style={metricCard('rgba(239,83,80,0.12)')}>
              <div style={{ color: '#888', fontSize: '0.75rem', marginBottom: 4 }}>最大误差</div>
              <div style={{ color: '#ef5350', fontSize: '1.6rem', fontWeight: 700 }}>{result.metrics.max_error}°C</div>
            </div>
            <div style={metricCard('rgba(129,212,250,0.12)')}>
              <div style={{ color: '#888', fontSize: '0.75rem', marginBottom: 4 }}>偏差 (Bias)</div>
              <div style={{ color: '#81d4fa', fontSize: '1.6rem', fontWeight: 700 }}>{result.metrics.bias > 0 ? '+' : ''}{result.metrics.bias}°C</div>
              <div style={{ color: '#666', fontSize: '0.7rem' }}>{result.metrics.bias > 0 ? '偏高' : result.metrics.bias < 0 ? '偏低' : '无偏'}</div>
            </div>
          </div>

          <div style={{ ...card, padding: '20px 16px' }}>
            <h4 style={{ color: '#ccc', marginBottom: 16, fontSize: '0.95rem' }}>
              预测 vs 实际温度 ({result.test_days} 天回测)
            </h4>
            <ResponsiveContainer width="100%" height={320}>
              <ComposedChart data={result.daily} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                <defs>
                  <linearGradient id="errorFill" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="#ef5350" stopOpacity={0.3} />
                    <stop offset="100%" stopColor="#ef5350" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="date" stroke="#666" tick={{ fontSize: 11 }}
                  tickFormatter={d => d.slice(5)} interval={Math.max(0, Math.floor(result.daily.length / 8))} />
                <YAxis stroke="#666" tick={{ fontSize: 12 }} unit="°C" />
                <Tooltip
                  contentStyle={{ background: '#1a1a2e', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8 }}
                  labelStyle={{ color: '#ccc' }}
                  formatter={(v, name) => [`${v}°C`, name === 'actual' ? '实际' : '预测']}
                />
                <Legend formatter={v => v === 'actual' ? '实际最高温' : '模型预测'} />
                <Line type="monotone" dataKey="actual" stroke="#667eea" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="predicted" stroke="#f093fb" strokeWidth={2} dot={false} strokeDasharray="6 3" />
              </ComposedChart>
            </ResponsiveContainer>
          </div>

          <div style={{ ...card, padding: '20px 16px' }}>
            <h4 style={{ color: '#ccc', marginBottom: 16, fontSize: '0.95rem' }}>
              逐日误差分布
            </h4>
            <ResponsiveContainer width="100%" height={220}>
              <BarChart data={result.daily} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="date" stroke="#666" tick={{ fontSize: 11 }}
                  tickFormatter={d => d.slice(5)} interval={Math.max(0, Math.floor(result.daily.length / 8))} />
                <YAxis stroke="#666" tick={{ fontSize: 12 }} unit="°C" />
                <Tooltip
                  contentStyle={{ background: '#1a1a2e', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8 }}
                  labelStyle={{ color: '#ccc' }}
                  formatter={(v) => [`${v}°C`, '误差']}
                />
                <ReferenceLine y={0} stroke="rgba(255,255,255,0.2)" />
                <ReferenceLine y={1} stroke="rgba(174,213,129,0.3)" strokeDasharray="4 4" label={{ value: '+1°C', fill: '#aed581', fontSize: 10, position: 'right' }} />
                <ReferenceLine y={-1} stroke="rgba(174,213,129,0.3)" strokeDasharray="4 4" label={{ value: '-1°C', fill: '#aed581', fontSize: 10, position: 'right' }} />
                <Bar dataKey="error" radius={[3, 3, 0, 0]} fill="#667eea"
                  shape={(props) => {
                    const { x, y, width, height, error } = props
                    const c = errorColor(error)
                    const realY = error >= 0 ? y : y
                    const realH = Math.abs(height)
                    return <rect x={x} y={realY} width={width} height={realH} rx={3} fill={c} fillOpacity={0.7} />
                  }}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div style={{ ...card, overflow: 'hidden', padding: 0 }}>
            <div style={{ padding: '14px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
              <h4 style={{ color: '#ccc', fontSize: '0.95rem', margin: 0 }}>回测详情表</h4>
            </div>
            <div style={{ overflowX: 'auto', maxHeight: 400 }}>
              <table style={{ width: '100%', borderCollapse: 'collapse' }}>
                <thead style={{ position: 'sticky', top: 0, background: '#141425' }}>
                  <tr>
                    {['日期', '实际 °C', '预测 °C', '误差 °C'].map(h => (
                      <th key={h} style={{
                        padding: '10px 14px', borderBottom: '1px solid rgba(255,255,255,0.08)',
                        color: '#888', fontWeight: 600, fontSize: '0.82rem', textAlign: h === '日期' ? 'left' : 'right',
                      }}>{h}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {result.daily.map(d => (
                    <tr key={d.date} style={{ transition: 'background 0.15s' }}
                      onMouseEnter={e => e.currentTarget.style.background = 'rgba(255,255,255,0.03)'}
                      onMouseLeave={e => e.currentTarget.style.background = 'transparent'}>
                      <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#bbb', fontSize: '0.85rem' }}>{d.date}</td>
                      <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#667eea', fontSize: '0.85rem', textAlign: 'right', fontWeight: 600 }}>{d.actual}</td>
                      <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#f093fb', fontSize: '0.85rem', textAlign: 'right' }}>{d.predicted}</td>
                      <td style={{
                        padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)',
                        fontSize: '0.85rem', textAlign: 'right', fontWeight: 600,
                        color: errorColor(d.error),
                      }}>{d.error > 0 ? '+' : ''}{d.error}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div style={{
            padding: '14px 20px', background: 'rgba(255,255,255,0.03)',
            borderRadius: 10, border: '1px solid rgba(255,255,255,0.06)',
            color: '#888', fontSize: '0.8rem', lineHeight: 1.8,
          }}>
            <div style={{ color: '#aaa', fontWeight: 600, marginBottom: 4 }}>v5 集成模型详情</div>
            <div>训练集: {result.train_days} 天 | 测试集: {result.test_days} 天 | 地区: {result.region} | 特征: {result.n_features || '?'} 维</div>
            {result.model_weights && (
              <div>
                模型权重: {Object.entries(result.model_weights).map(([k, v]) => (
                  <span key={k} style={{
                    display: 'inline-block', margin: '2px 4px', padding: '1px 8px',
                    borderRadius: 4, fontSize: '0.75rem',
                    background: k === 'GBR' ? 'rgba(102,126,234,0.15)' : k === 'XGB' ? 'rgba(240,147,251,0.15)' : 'rgba(174,213,129,0.15)',
                    color: k === 'GBR' ? '#667eea' : k === 'XGB' ? '#f093fb' : '#aed581',
                  }}>
                    {k}: {(v * 100).toFixed(1)}%
                  </span>
                ))}
              </div>
            )}
            {result.bias_correction != null && (
              <div>偏差修正: <span style={{ color: '#81d4fa' }}>{result.bias_correction > 0 ? '+' : ''}{result.bias_correction}°C</span></div>
            )}
          </div>
        </>
      )}
    </>
  )
}

function RealtimeView({ city, data, loading, wuLive, wuLoading, onRefresh, onFetchWu, autoRefresh, setAutoRefresh }) {
  const localDate = data?.local_date || new Date().toISOString().slice(0, 10)
  const today = localDate

  const todayPred = data?.predictions?.find(p => p.is_today)
  const tomorrowPred = data?.predictions?.find(p => !p.is_past && !p.is_today)
  const todayWu = wuLive?.[today]

  const timeline = []
  if (data) {
    for (const rw of (data.recent_weather || [])) {
      const pred = data.predictions?.find(p => p.date === rw.date)
      timeline.push({
        date: rw.date, type: 'past',
        actual: rw.max_temp, predicted: pred?.predicted_max_temp ?? null,
        error: pred ? Math.round((pred.predicted_max_temp - rw.max_temp) * 10) / 10 : null,
      })
    }
    for (const p of (data.predictions || [])) {
      if (!timeline.find(t => t.date === p.date)) {
        timeline.push({
          date: p.date, type: p.is_today ? 'today' : 'future',
          actual: p.actual_max_temp, predicted: p.predicted_max_temp,
          error: p.actual_max_temp != null ? Math.round((p.predicted_max_temp - p.actual_max_temp) * 10) / 10 : null,
        })
      }
    }
    timeline.sort((a, b) => a.date.localeCompare(b.date))
  }

  return (
    <>
      <div style={{ ...card, display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12 }}>
        <div>
          <h3 style={{ color: '#ccc', margin: 0, fontSize: '1rem' }}>
            实时追踪面板
            {data?.tz_label && (
              <span style={{ fontSize: '0.75rem', color: '#81d4fa', fontWeight: 400, marginLeft: 10, background: 'rgba(129,212,250,0.1)', padding: '2px 8px', borderRadius: 4 }}>
                {data.tz_label}
              </span>
            )}
          </h3>
          <p style={{ color: '#888', fontSize: '0.82rem', margin: '4px 0 0' }}>
            当地时间: <span style={{ color: '#aed581', fontWeight: 600 }}>{data?.local_time || '--'}</span>
            {data?.local_date && <span> · 当地日期: <span style={{ color: '#81d4fa' }}>{data.local_date}</span></span>}
            {data?.server_date && data?.local_date !== data?.server_date && (
              <span style={{ color: '#ffb74d', fontSize: '0.75rem' }}> (服务器日期: {data.server_date})</span>
            )}
          </p>
        </div>
        <div style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
          <label style={{
            display: 'flex', alignItems: 'center', gap: 6,
            color: autoRefresh ? '#aed581' : '#888', fontSize: '0.82rem', cursor: 'pointer',
          }}>
            <input type="checkbox" checked={autoRefresh} onChange={e => setAutoRefresh(e.target.checked)}
              style={{ accentColor: '#667eea' }} />
            自动刷新 (60s)
          </label>
          <button className="btn btn-secondary" onClick={onRefresh} disabled={loading} style={{ fontSize: '0.82rem', padding: '7px 16px' }}>
            {loading ? '刷新中...' : '刷新'}
          </button>
          <button className="btn btn-primary" onClick={onFetchWu} disabled={wuLoading} style={{ fontSize: '0.82rem', padding: '7px 16px' }}>
            {wuLoading ? '获取中...' : '获取 WU 实况'}
          </button>
        </div>
      </div>

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))', gap: 16, marginBottom: 24 }}>
        <div style={{
          ...metricCard('rgba(102,126,234,0.12)'), textAlign: 'left',
          borderLeft: '4px solid #667eea', display: 'flex', flexDirection: 'column', gap: 4,
        }}>
          <div style={{ color: '#888', fontSize: '0.75rem' }}>今日预测最高温 <span style={{ color: '#81d4fa', fontSize: '0.7rem' }}>{data?.tz_label || ''}</span></div>
          <div style={{ color: '#667eea', fontSize: '2rem', fontWeight: 700 }}>
            {todayPred ? `${todayPred.predicted_max_temp}°C` : '--'}
          </div>
          <div style={{ color: '#555', fontSize: '0.75rem' }}>{today} (当地)</div>
        </div>

        <div style={{
          ...metricCard('rgba(240,147,251,0.12)'), textAlign: 'left',
          borderLeft: '4px solid #f093fb', display: 'flex', flexDirection: 'column', gap: 4,
        }}>
          <div style={{ color: '#888', fontSize: '0.75rem' }}>明日预测最高温</div>
          <div style={{ color: '#f093fb', fontSize: '2rem', fontWeight: 700 }}>
            {tomorrowPred ? `${tomorrowPred.predicted_max_temp}°C` : '--'}
          </div>
          <div style={{ color: '#555', fontSize: '0.75rem' }}>{tomorrowPred?.date || ''}</div>
        </div>

        <div style={{
          ...metricCard(todayWu ? 'rgba(174,213,129,0.12)' : 'rgba(255,255,255,0.04)'), textAlign: 'left',
          borderLeft: `4px solid ${todayWu ? '#aed581' : '#555'}`, display: 'flex', flexDirection: 'column', gap: 4,
        }}>
          <div style={{ color: '#888', fontSize: '0.75rem' }}>WU 实况最高温</div>
          <div style={{ color: todayWu ? '#aed581' : '#666', fontSize: '2rem', fontWeight: 700 }}>
            {todayWu ? `${todayWu.max_temp}°C` : wuLoading ? '...' : '未获取'}
          </div>
          {todayWu && todayPred && (
            <div style={{
              fontSize: '0.8rem', fontWeight: 600,
              color: Math.abs(todayPred.predicted_max_temp - todayWu.max_temp) <= 1 ? '#aed581'
                : Math.abs(todayPred.predicted_max_temp - todayWu.max_temp) <= 2 ? '#ffb74d' : '#ef5350',
            }}>
              误差: {(todayPred.predicted_max_temp - todayWu.max_temp) > 0 ? '+' : ''}
              {Math.round((todayPred.predicted_max_temp - todayWu.max_temp) * 10) / 10}°C
            </div>
          )}
        </div>

        {todayWu && (
          <div style={{
            ...metricCard('rgba(129,212,250,0.08)'), textAlign: 'left',
            borderLeft: '4px solid #81d4fa', display: 'flex', flexDirection: 'column', gap: 4,
          }}>
            <div style={{ color: '#888', fontSize: '0.75rem' }}>WU 今日详情</div>
            <div style={{ color: '#81d4fa', fontSize: '0.9rem', lineHeight: 1.8 }}>
              <div>最低温: <b>{todayWu.min_temp}°C</b></div>
              {todayWu.avg_humidity != null && <div>湿度: <b>{todayWu.avg_humidity}%</b></div>}
              {todayWu.avg_wind != null && <div>风速: <b>{todayWu.avg_wind} km/h</b></div>}
            </div>
          </div>
        )}
      </div>

      {timeline.length > 0 && (
        <div style={{ ...card, padding: '20px 16px' }}>
          <h4 style={{ color: '#ccc', marginBottom: 16, fontSize: '0.95rem' }}>
            时间线: 预测 vs 实际
          </h4>
          <ResponsiveContainer width="100%" height={280}>
            <ComposedChart data={timeline} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
              <XAxis dataKey="date" stroke="#666" tick={{ fontSize: 11 }} tickFormatter={d => d.slice(5)} />
              <YAxis stroke="#666" tick={{ fontSize: 12 }} unit="°C" />
              <Tooltip
                contentStyle={{ background: '#1a1a2e', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 8 }}
                labelStyle={{ color: '#ccc' }}
                formatter={(v, name) => {
                  if (v == null) return ['--', name]
                  const label = name === 'actual' ? '实际' : '预测'
                  return [`${v}°C`, label]
                }}
              />
              <Legend formatter={v => v === 'actual' ? '实际最高温' : '模型预测'} />
              <Line type="monotone" dataKey="actual" stroke="#667eea" strokeWidth={2.5} dot={{ r: 3 }} connectNulls={false} />
              <Line type="monotone" dataKey="predicted" stroke="#f093fb" strokeWidth={2} dot={{ r: 3 }} strokeDasharray="6 3" />
            </ComposedChart>
          </ResponsiveContainer>
        </div>
      )}

      {data?.recent_weather?.length > 0 && (
        <div style={{ ...card, overflow: 'hidden', padding: 0 }}>
          <div style={{ padding: '14px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
            <h4 style={{ color: '#ccc', fontSize: '0.95rem', margin: 0 }}>近期天气记录</h4>
          </div>
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse' }}>
              <thead>
                <tr>
                  {['日期', '最高温', '最低温', '均温', '湿度', '风速'].map(h => (
                    <th key={h} style={{
                      padding: '10px 14px', borderBottom: '1px solid rgba(255,255,255,0.08)',
                      color: '#888', fontWeight: 600, fontSize: '0.82rem', textAlign: h === '日期' ? 'left' : 'right',
                    }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.recent_weather.map(r => (
                  <tr key={r.date}>
                    <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: r.date === today ? '#667eea' : '#bbb', fontSize: '0.85rem', fontWeight: r.date === today ? 600 : 400 }}>
                      {r.date}{r.date === today ? ' (今)' : ''}
                    </td>
                    <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#f093fb', fontSize: '0.85rem', textAlign: 'right', fontWeight: 600 }}>{r.max_temp}°C</td>
                    <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#81d4fa', fontSize: '0.85rem', textAlign: 'right' }}>{r.min_temp}°C</td>
                    <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#bbb', fontSize: '0.85rem', textAlign: 'right' }}>{r.avg_temp}°C</td>
                    <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#bbb', fontSize: '0.85rem', textAlign: 'right' }}>{r.avg_humidity != null ? `${r.avg_humidity}%` : '-'}</td>
                    <td style={{ padding: '9px 14px', borderBottom: '1px solid rgba(255,255,255,0.04)', color: '#bbb', fontSize: '0.85rem', textAlign: 'right' }}>{r.avg_wind_speed != null ? `${r.avg_wind_speed} km/h` : '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </>
  )
}
