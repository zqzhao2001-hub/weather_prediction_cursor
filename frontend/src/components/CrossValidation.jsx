import React, { useState, useEffect } from 'react'
import axios from 'axios'

const WU_API_BASE = 'https://api.weather.com/v1/location'
const WU_KEY = 'e1f10a1e78da46f5b10a1e78da96f525'

const CITY_WU = {
  seoul:    { station: 'RKSI:9:KR', offset: 9 },
  nyc:      { station: 'KLGA:9:US', offset: -5 },
  london:   { station: 'EGLL:9:GB', offset: 0 },
  miami:    { station: 'KMIA:9:US', offset: -5 },
  seattle:  { station: 'KSEA:9:US', offset: -8 },
  ankara:   { station: 'LTAC:9:TR', offset: 3 },
  tokyo:    { station: 'RJTT:9:JP', offset: 9 },
  toronto:  { station: 'CYYZ:9:CA', offset: -5 },
  paris:    { station: 'LFPG:9:FR', offset: 1 },
  hongkong: { station: 'VHHH:9:HK', offset: 8 },
  shanghai: { station: 'ZSSS:9:CN', offset: 8 },
}

function aggregateWu(observations, offset) {
  const daily = {}
  for (const obs of observations) {
    if (!obs.valid_time_gmt || obs.temp == null) continue
    const dt = new Date((obs.valid_time_gmt + offset * 3600) * 1000)
    const key = dt.toISOString().slice(0, 10)
    if (!daily[key]) daily[key] = []
    daily[key].push(obs.temp)
  }
  const result = {}
  for (const [d, temps] of Object.entries(daily)) {
    result[d] = Math.max(...temps)
  }
  return result
}

export default function CrossValidation() {
  const [targetDate, setTargetDate] = useState(() => {
    const d = new Date()
    d.setDate(d.getDate() - 1)
    return d.toISOString().slice(0, 10)
  })
  const [results, setResults] = useState([])
  const [loading, setLoading] = useState(false)
  const [syncing, setSyncing] = useState(false)
  const [message, setMessage] = useState('')
  const [pmEditing, setPmEditing] = useState(null)
  const [pmValue, setPmValue] = useState('')

  const fetchCrossValidation = async (dt) => {
    try {
      const r = await axios.get('/api/cross-validate', { params: { dt } })
      setResults(r.data.results)
    } catch {}
  }

  useEffect(() => { fetchCrossValidation(targetDate) }, [targetDate])

  const handleSyncAllWU = async () => {
    const total = Object.keys(CITY_WU).length
    setSyncing(true)
    setMessage(`正在从 WU 获取 ${total} 个城市实际温度...`)
    const allWu = {}
    let successCount = 0
    const errors = []
    const dateNum = targetDate.replace(/-/g, '')

    for (const [cityId, cfg] of Object.entries(CITY_WU)) {
      try {
        setMessage(`正在获取 ${cityId} (${successCount}/${total})...`)
        const url = `${WU_API_BASE}/${cfg.station}/observations/historical.json`
        const resp = await axios.get(url, {
          params: { apiKey: WU_KEY, units: 'm', startDate: dateNum, endDate: dateNum },
          timeout: 15000,
        })
        const obs = resp.data?.observations || []
        if (obs.length > 0) {
          const daily = aggregateWu(obs, cfg.offset)
          const entries = Object.entries(daily).map(([d, t]) => ({ date: d, max_temp: t }))
          if (entries.length > 0) {
            allWu[cityId] = entries
            successCount++
          } else {
            errors.push(`${cityId}: 聚合后无数据`)
          }
        } else {
          errors.push(`${cityId}: API 返回 0 条观测`)
        }
      } catch (err) {
        const code = err.response?.status
        const msg = code === 403 ? '403 限流' : code === 401 ? '401 认证失败' : code ? `HTTP ${code}` : err.message
        errors.push(`${cityId}: ${msg}`)
      }
      await new Promise(r => setTimeout(r, 500))
    }

    if (Object.keys(allWu).length > 0) {
      try {
        await axios.post('/api/sync-wu-all', allWu)
      } catch (err) {
        errors.push(`保存失败: ${err.message}`)
      }
    }

    let resultMsg = `WU 同步完成: ${successCount}/${total} 个城市有数据`
    if (errors.length > 0) {
      resultMsg += ` | 失败: ${errors.join('; ')}`
    }
    setMessage(resultMsg)
    setSyncing(false)
    fetchCrossValidation(targetDate)
  }

  const handleUpdatePM = async (cityId) => {
    const val = parseFloat(pmValue)
    if (isNaN(val)) return
    try {
      await axios.post('/api/polymarket', [{ city: cityId, date: targetDate, consensus_temp: val }])
      setPmEditing(null)
      setPmValue('')
      fetchCrossValidation(targetDate)
    } catch {}
  }

  const getColor = (diff) => {
    if (diff == null) return '#666'
    const a = Math.abs(diff)
    if (a <= 1) return '#aed581'
    if (a <= 2) return '#ffeb3b'
    if (a <= 3) return '#ffb74d'
    return '#ef5350'
  }

  const getDiffLabel = (diff) => {
    if (diff == null) return '-'
    const sign = diff > 0 ? '+' : ''
    return `${sign}${diff}°`
  }

  return (
    <div>
      <div style={{
        background: 'rgba(255,255,255,0.04)', borderRadius: 12, padding: 24,
        border: '1px solid rgba(255,255,255,0.08)', marginBottom: 24,
      }}>
        <h2 style={{ color: '#ddd', fontSize: '1.1rem', margin: '0 0 8px' }}>
          三方数据交叉验证
        </h2>
        <p style={{ color: '#888', fontSize: '0.85rem', marginBottom: 20 }}>
          对比三个数据源：我们的 ML 模型预测 · <a href="https://polymarket.com/zh/climate-science/weather" target="_blank" rel="noreferrer" style={{ color: '#667eea' }}>Polymarket</a> 市场共识 · <a href="https://www.wunderground.com/" target="_blank" rel="noreferrer" style={{ color: '#667eea' }}>Weather Underground</a> 实际观测
          <br/><span style={{ color: '#666', fontSize: '0.78rem' }}>注: 各城市时区不同 (UTC-8 ~ UTC+9)，同一日期在各地对应不同本地时间，"当地已过" 表示 WU 数据理论上可获取</span>
        </p>
        <div style={{ display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap' }}>
          <input type="date" value={targetDate} onChange={e => setTargetDate(e.target.value)} style={{
            padding: '8px 14px', borderRadius: 8, border: '1px solid rgba(255,255,255,0.15)',
            background: 'rgba(255,255,255,0.06)', color: '#ddd', fontSize: '0.9rem', fontFamily: 'inherit',
          }} />
          <button className="btn btn-primary" onClick={handleSyncAllWU} disabled={syncing}>
            {syncing ? '同步中...' : '一键同步全部 WU 实际温度'}
          </button>
        </div>
        {message && (
          <div style={{
            marginTop: 12, padding: '10px 16px', background: 'rgba(102,126,234,0.15)',
            borderRadius: 8, color: '#a8b4ff', fontSize: '0.85rem',
          }}>{message}</div>
        )}
      </div>

      <div style={{
        background: 'rgba(255,255,255,0.03)', borderRadius: 12,
        border: '1px solid rgba(255,255,255,0.06)', overflow: 'hidden',
      }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 800 }}>
            <thead>
              <tr>
                <th style={th}>城市</th>
                <th style={{ ...th, textAlign: 'center', fontSize: '0.7rem' }}>时区 / 当地时间</th>
                <th style={{ ...th, textAlign: 'center' }}>
                  <div>🤖 模型预测</div>
                </th>
                <th style={{ ...th, textAlign: 'center' }}>
                  <div>📊 Polymarket</div>
                </th>
                <th style={{ ...th, textAlign: 'center' }}>
                  <div>🌡 WU 实际</div>
                </th>
                <th style={{ ...th, textAlign: 'center' }}>模型 vs PM</th>
                <th style={{ ...th, textAlign: 'center' }}>模型 vs WU</th>
                <th style={{ ...th, textAlign: 'center' }}>PM vs WU</th>
              </tr>
            </thead>
            <tbody>
              {results.map(r => (
                <tr key={r.city}
                  onMouseEnter={e => e.currentTarget.style.background = 'rgba(255,255,255,0.03)'}
                  onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                >
                  <td style={{ ...td, fontWeight: 600, color: '#ddd' }}>
                    <div>{r.city_name}</div>
                    <div style={{ fontSize: '0.7rem', color: '#555', fontWeight: 400 }}>{r.city_name_en}</div>
                  </td>
                  <td style={{ ...td, textAlign: 'center', whiteSpace: 'nowrap' }}>
                    <div style={{ color: '#81d4fa', fontSize: '0.78rem', fontWeight: 600 }}>{r.tz_label || ''}</div>
                    <div style={{ color: '#666', fontSize: '0.7rem' }}>{r.local_time || ''}</div>
                    {r.date_status && (
                      <div style={{
                        fontSize: '0.6rem', marginTop: 2,
                        color: r.date_status === 'future' ? '#ffb74d' : r.date_status === 'today' ? '#aed581' : '#888',
                      }}>
                        {r.date_status === 'future' ? '当地未到' : r.date_status === 'today' ? '当地今天' : '当地已过'}
                      </div>
                    )}
                  </td>
                  <td style={{ ...td, textAlign: 'center', color: '#f093fb', fontWeight: 700, fontSize: '1.05rem' }}>
                    {r.our_prediction != null ? `${r.our_prediction}°` : '-'}
                  </td>
                  <td style={{ ...td, textAlign: 'center' }}>
                    {pmEditing === r.city ? (
                      <div style={{ display: 'flex', gap: 4, justifyContent: 'center' }}>
                        <input type="number" step="0.1" value={pmValue}
                          onChange={e => setPmValue(e.target.value)}
                          onKeyDown={e => e.key === 'Enter' && handleUpdatePM(r.city)}
                          style={{
                            width: 60, padding: '3px 6px', borderRadius: 4,
                            border: '1px solid rgba(255,255,255,0.2)',
                            background: 'rgba(255,255,255,0.08)', color: '#ddd', fontSize: '0.85rem',
                          }}
                          autoFocus
                        />
                        <button onClick={() => handleUpdatePM(r.city)} style={{
                          padding: '2px 8px', borderRadius: 4, border: 'none',
                          background: '#667eea', color: '#fff', fontSize: '0.75rem', cursor: 'pointer',
                        }}>✓</button>
                        <button onClick={() => setPmEditing(null)} style={{
                          padding: '2px 8px', borderRadius: 4, border: 'none',
                          background: 'rgba(255,255,255,0.1)', color: '#888', fontSize: '0.75rem', cursor: 'pointer',
                        }}>✗</button>
                      </div>
                    ) : (
                      <div
                        style={{ cursor: 'pointer', color: '#667eea', fontWeight: 700, fontSize: '1.05rem' }}
                        onClick={() => { setPmEditing(r.city); setPmValue(r.polymarket_consensus ?? '') }}
                        title="点击编辑"
                      >
                        {r.polymarket_consensus != null ? (
                          <span>{r.polymarket_consensus}°
                            {r.polymarket_confidence != null && (
                              <span style={{ fontSize: '0.65rem', color: '#555', fontWeight: 400, marginLeft: 4 }}>
                                {r.polymarket_confidence}%
                              </span>
                            )}
                          </span>
                        ) : (
                          <span style={{ color: '#444', fontSize: '0.8rem' }}>+添加</span>
                        )}
                      </div>
                    )}
                  </td>
                  <td style={{ ...td, textAlign: 'center', color: '#4fc3f7', fontWeight: 700, fontSize: '1.05rem' }}>
                    {r.wu_actual != null ? `${r.wu_actual}°` : '-'}
                  </td>
                  <td style={{ ...td, textAlign: 'center', color: getColor(r.diff_vs_polymarket), fontWeight: 600 }}>
                    {getDiffLabel(r.diff_vs_polymarket)}
                  </td>
                  <td style={{ ...td, textAlign: 'center', color: getColor(r.diff_vs_wu), fontWeight: 600 }}>
                    {getDiffLabel(r.diff_vs_wu)}
                  </td>
                  <td style={{ ...td, textAlign: 'center', color: getColor(r.pm_vs_wu), fontWeight: 600 }}>
                    {getDiffLabel(r.pm_vs_wu)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div style={{
          padding: '12px 20px', borderTop: '1px solid rgba(255,255,255,0.06)',
          display: 'flex', gap: 20, flexWrap: 'wrap', alignItems: 'center',
        }}>
          <span style={{ fontSize: '0.75rem', color: '#666' }}>误差着色:</span>
          {[
            { label: '≤1°C', color: '#aed581' },
            { label: '≤2°C', color: '#ffeb3b' },
            { label: '≤3°C', color: '#ffb74d' },
            { label: '>3°C', color: '#ef5350' },
          ].map(l => (
            <span key={l.label} style={{ display: 'flex', alignItems: 'center', gap: 4, fontSize: '0.75rem' }}>
              <span style={{ width: 10, height: 10, borderRadius: '50%', background: l.color, display: 'inline-block' }} />
              <span style={{ color: '#888' }}>{l.label}</span>
            </span>
          ))}
          <span style={{ marginLeft: 'auto', fontSize: '0.75rem', color: '#555' }}>
            点击 Polymarket 列可编辑共识温度
          </span>
        </div>
      </div>
    </div>
  )
}

const th = {
  padding: '12px 14px',
  borderBottom: '1px solid rgba(255,255,255,0.08)',
  color: '#888',
  fontWeight: 600,
  fontSize: '0.78rem',
  textAlign: 'left',
  background: '#1a1740',
  whiteSpace: 'nowrap',
}

const td = {
  padding: '12px 14px',
  borderBottom: '1px solid rgba(255,255,255,0.05)',
  fontSize: '0.85rem',
}
