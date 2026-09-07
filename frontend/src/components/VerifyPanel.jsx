import React, { useState, useEffect } from 'react'
import axios from 'axios'

const WU_API_BASE = 'https://api.weather.com/v1/location'
const WU_KEY = 'e1f10a1e78da46f5b10a1e78da96f525'

const CITY_WU_MAP = {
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

function aggregateWuDaily(observations, tzOffset = 9) {
  const daily = {}
  for (const obs of observations) {
    const ts = obs.valid_time_gmt
    if (!ts || obs.temp == null) continue
    const dtUtc = new Date(ts * 1000)
    const dtLocal = new Date(dtUtc.getTime() + tzOffset * 3600 * 1000)
    const dayKey = dtLocal.toISOString().slice(0, 10)
    if (!daily[dayKey]) daily[dayKey] = []
    daily[dayKey].push(obs.temp)
  }
  const result = {}
  for (const [day, temps] of Object.entries(daily)) {
    result[day] = { date: day, max_temp: Math.max(...temps) }
  }
  return result
}

export default function VerifyPanel({ city = 'seoul', cityConfig }) {
  const [targetDate, setTargetDate] = useState('')
  const [result, setResult] = useState(null)
  const [comparisons, setComparisons] = useState([])
  const [loading, setLoading] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [error, setError] = useState('')
  const [syncMsg, setSyncMsg] = useState('')

  const wu = CITY_WU_MAP[city] || CITY_WU_MAP.seoul
  const wuUrl = `${WU_API_BASE}/${wu.station}/observations/historical.json`

  const fetchComparisons = () => {
    axios.get('/api/compare', { params: { city } }).then(res => {
      setComparisons(res.data.comparisons)
    }).catch(() => {})
  }

  useEffect(() => {
    setResult(null)
    setError('')
    setSyncMsg('')
    fetchComparisons()
  }, [city])

  const handleSyncWU = async () => {
    setSyncing(true)
    setSyncMsg('正在从 Weather Underground 获取实际数据...')
    setError('')
    try {
      const needSync = comparisons.filter(c => c.actual_max_temp == null).map(c => c.date)
      if (needSync.length === 0) {
        setSyncMsg('所有日期已有实际数据，无需同步')
        setSyncing(false)
        return
      }
      const minDate = needSync[0].replace(/-/g, '')
      const maxDate = needSync[needSync.length - 1].replace(/-/g, '')
      const resp = await axios.get(wuUrl, {
        params: { apiKey: WU_KEY, units: 'm', startDate: minDate, endDate: maxDate },
        timeout: 30000,
      })
      const observations = resp.data?.observations || []
      if (observations.length === 0) {
        setSyncMsg('WU API 暂无数据（可能该日期尚未过去）')
        setSyncing(false)
        return
      }
      const daily = aggregateWuDaily(observations, wu.offset)
      const wuData = Object.values(daily)
      const saveResp = await axios.post('/api/sync-wu', wuData, { params: { city } })
      setSyncMsg(saveResp.data.message)
      fetchComparisons()
    } catch (err) {
      const msg = err.response?.status === 403 ? 'WU API 限流，请稍后再试' : err.message
      setSyncMsg(`同步失败: ${msg}`)
    } finally {
      setSyncing(false)
    }
  }

  const handleVerify = async () => {
    if (!targetDate) return
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const dateNum = targetDate.replace(/-/g, '')
      const resp = await axios.get(wuUrl, {
        params: { apiKey: WU_KEY, units: 'm', startDate: dateNum, endDate: dateNum },
        timeout: 30000,
      })
      const obs = resp.data?.observations || []
      const daily = aggregateWuDaily(obs, wu.offset)
      const dayData = daily[targetDate]

      const predResp = await axios.get('/api/compare', { params: { city } })
      const pred = predResp.data.comparisons.find(c => c.date === targetDate)

      setResult({
        wu_max_temp: dayData ? dayData.max_temp : null,
        predicted_max_temp: pred ? pred.predicted_max_temp : null,
        pred_error: (dayData && pred) ? Math.round(Math.abs(pred.predicted_max_temp - dayData.max_temp) * 10) / 10 : null,
      })

      if (dayData) {
        await axios.post('/api/sync-wu', [{ date: targetDate, max_temp: dayData.max_temp }], { params: { city } })
        fetchComparisons()
      }
    } catch (err) {
      setError(err.response?.status === 403 ? 'WU API 限流，请稍后再试' : err.response?.data?.detail || err.message)
    } finally {
      setLoading(false)
    }
  }

  const cellStyle = {
    padding: '10px 14px',
    borderBottom: '1px solid rgba(255,255,255,0.05)',
    fontSize: '0.85rem',
  }

  return (
    <div>
      <div style={{
        background: 'rgba(255,255,255,0.04)', borderRadius: 12, padding: 24,
        border: '1px solid rgba(255,255,255,0.08)', marginBottom: 24,
      }}>
        <h3 style={{ color: '#ccc', marginBottom: 16, fontSize: '1rem' }}>
          验证预测 vs Weather Underground 实际数据
        </h3>
        <p style={{ color: '#888', fontSize: '0.85rem', marginBottom: 16 }}>
          浏览器直接从 WU {wu.station.split(':')[0]} 站点获取实际观测的最高温度
        </p>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <button className="btn btn-primary" onClick={handleSyncWU} disabled={syncing}>
            {syncing ? '同步中...' : '同步 WU 数据'}
          </button>
          <input type="date" value={targetDate} onChange={e => setTargetDate(e.target.value)} style={{
            padding: '8px 14px', borderRadius: 8, border: '1px solid rgba(255,255,255,0.15)',
            background: 'rgba(255,255,255,0.06)', color: '#ddd', fontSize: '0.9rem', fontFamily: 'inherit',
          }} />
          <button className="btn btn-secondary" onClick={handleVerify} disabled={loading || !targetDate}>
            {loading ? '验证中...' : '单日验证'}
          </button>
        </div>

        {syncMsg && (
          <div style={{
            marginTop: 12, padding: '10px 16px', background: 'rgba(102,126,234,0.15)',
            borderRadius: 8, color: '#a8b4ff', fontSize: '0.85rem',
          }}>{syncMsg}</div>
        )}
        {error && (
          <div style={{
            marginTop: 12, padding: '12px 16px', background: 'rgba(239,83,80,0.15)',
            borderRadius: 8, color: '#ef5350', fontSize: '0.9rem',
          }}>{error}</div>
        )}

        {result && (
          <div style={{ marginTop: 16, display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 16 }}>
            <div style={{ background: 'rgba(102,126,234,0.1)', borderRadius: 10, padding: 16, textAlign: 'center' }}>
              <div style={{ color: '#888', fontSize: '0.8rem', marginBottom: 6 }}>WU 实际最高温</div>
              <div style={{ color: '#667eea', fontSize: '1.8rem', fontWeight: 700 }}>
                {result.wu_max_temp != null ? `${result.wu_max_temp}°C` : '无数据'}
              </div>
            </div>
            <div style={{ background: 'rgba(240,147,251,0.1)', borderRadius: 10, padding: 16, textAlign: 'center' }}>
              <div style={{ color: '#888', fontSize: '0.8rem', marginBottom: 6 }}>模型预测最高温</div>
              <div style={{ color: '#f093fb', fontSize: '1.8rem', fontWeight: 700 }}>
                {result.predicted_max_temp != null ? `${result.predicted_max_temp}°C` : '无预测'}
              </div>
            </div>
            {result.pred_error != null && (
              <div style={{
                background: result.pred_error <= 2 ? 'rgba(174,213,129,0.1)' : 'rgba(255,183,77,0.1)',
                borderRadius: 10, padding: 16, textAlign: 'center',
              }}>
                <div style={{ color: '#888', fontSize: '0.8rem', marginBottom: 6 }}>预测误差</div>
                <div style={{ color: result.pred_error <= 2 ? '#aed581' : '#ffb74d', fontSize: '1.8rem', fontWeight: 700 }}>
                  {result.pred_error}°C
                </div>
              </div>
            )}
          </div>
        )}
      </div>

      <div style={{
        background: 'rgba(255,255,255,0.03)', borderRadius: 12,
        border: '1px solid rgba(255,255,255,0.06)', overflow: 'hidden',
      }}>
        <div style={{
          padding: '16px 20px', borderBottom: '1px solid rgba(255,255,255,0.06)',
          display: 'flex', justifyContent: 'space-between', alignItems: 'center',
        }}>
          <h3 style={{ color: '#ccc', fontSize: '1rem', margin: 0 }}>预测 vs WU实际 对比记录</h3>
          <span style={{ color: '#666', fontSize: '0.8rem' }}>WU {wu.station.split(':')[0]}</span>
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={{ ...cellStyle, color: '#888', fontWeight: 600 }}>日期</th>
                <th style={{ ...cellStyle, color: '#888', fontWeight: 600, textAlign: 'right' }}>预测 °C</th>
                <th style={{ ...cellStyle, color: '#888', fontWeight: 600, textAlign: 'right' }}>WU实际 °C</th>
                <th style={{ ...cellStyle, color: '#888', fontWeight: 600, textAlign: 'right' }}>误差 °C</th>
              </tr>
            </thead>
            <tbody>
              {comparisons.length === 0 && (
                <tr><td colSpan={4} style={{ ...cellStyle, textAlign: 'center', color: '#666' }}>暂无对比数据</td></tr>
              )}
              {comparisons.map(c => (
                <tr key={c.date}>
                  <td style={{ ...cellStyle, color: '#bbb' }}>{c.date}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#f093fb' }}>{c.predicted_max_temp}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#667eea', fontWeight: 600 }}>{c.actual_max_temp ?? '-'}</td>
                  <td style={{
                    ...cellStyle, textAlign: 'right',
                    fontWeight: c.error != null ? 600 : 400,
                    color: c.error != null ? (c.error <= 2 ? '#aed581' : '#ffb74d') : '#666',
                  }}>{c.error ?? '-'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
