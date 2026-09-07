import React from 'react'

function getTempColor(temp) {
  if (temp <= 0) return '#4fc3f7'
  if (temp <= 10) return '#81d4fa'
  if (temp <= 20) return '#aed581'
  if (temp <= 30) return '#ffb74d'
  return '#ef5350'
}

export default function CityOverview({ allPredictions, stats, cities, onSelectCity }) {
  if (!allPredictions || Object.keys(allPredictions).length === 0) {
    return <div className="empty-state">暂无预测数据，请先点击「一键爬取 & 预测」</div>
  }

  const tomorrow = Object.values(allPredictions)[0]?.predictions?.[0]?.date
  const dates = Object.values(allPredictions)[0]?.predictions?.map(p => p.date) || []

  return (
    <div>
      <h2 className="section-title" style={{ marginBottom: 20 }}>全球 9 城市 · 未来 7 天最高温预测</h2>

      <div style={{
        background: 'rgba(255,255,255,0.03)',
        borderRadius: 12,
        border: '1px solid rgba(255,255,255,0.06)',
        overflow: 'hidden',
      }}>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse', minWidth: 700 }}>
            <thead>
              <tr>
                <th style={thStyle}>城市</th>
                {dates.map(d => (
                  <th key={d} style={{ ...thStyle, textAlign: 'center' }}>{d.slice(5)}</th>
                ))}
                <th style={{ ...thStyle, textAlign: 'center' }}>数据天数</th>
              </tr>
            </thead>
            <tbody>
              {cities.map(c => {
                const cp = allPredictions[c.id]
                if (!cp) return null
                const st = stats?.cities?.[c.id]
                return (
                  <tr key={c.id}
                    style={{ cursor: 'pointer', transition: 'background 0.15s' }}
                    onClick={() => onSelectCity(c.id)}
                    onMouseEnter={e => e.currentTarget.style.background = 'rgba(255,255,255,0.04)'}
                    onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                  >
                    <td style={{ ...tdStyle, fontWeight: 600, color: '#ddd' }}>
                      <div>{c.name}</div>
                      <div style={{ fontSize: '0.7rem', color: '#666', fontWeight: 400 }}>{c.name_en}</div>
                    </td>
                    {cp.predictions.map(p => (
                      <td key={p.date} style={{ ...tdStyle, textAlign: 'center' }}>
                        <span style={{
                          color: getTempColor(p.predicted_max_temp),
                          fontWeight: 700,
                          fontSize: '1.05rem',
                        }}>
                          {p.predicted_max_temp}°
                        </span>
                      </td>
                    ))}
                    <td style={{ ...tdStyle, textAlign: 'center', color: '#666' }}>
                      {st?.records || 0}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      <p style={{ color: '#555', fontSize: '0.8rem', marginTop: 16, textAlign: 'center' }}>
        点击城市行可查看详情 · 温度单位: °C
      </p>
    </div>
  )
}

const thStyle = {
  padding: '12px 14px',
  borderBottom: '1px solid rgba(255,255,255,0.08)',
  color: '#888',
  fontWeight: 600,
  fontSize: '0.8rem',
  textAlign: 'left',
  position: 'sticky',
  top: 0,
  background: '#1a1740',
}

const tdStyle = {
  padding: '12px 14px',
  borderBottom: '1px solid rgba(255,255,255,0.05)',
  fontSize: '0.85rem',
}
