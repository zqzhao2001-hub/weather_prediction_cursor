import React, { useState } from 'react'

export default function DataTable({ records }) {
  const [page, setPage] = useState(0)
  const perPage = 20

  if (!records || records.length === 0) {
    return <div className="empty-state">暂无历史数据</div>
  }

  const reversed = [...records].reverse()
  const totalPages = Math.ceil(reversed.length / perPage)
  const pageData = reversed.slice(page * perPage, (page + 1) * perPage)

  const cellStyle = {
    padding: '10px 14px',
    borderBottom: '1px solid rgba(255,255,255,0.05)',
    fontSize: '0.85rem',
  }

  const headerStyle = {
    ...cellStyle,
    color: '#888',
    fontWeight: 600,
    fontSize: '0.8rem',
    textTransform: 'uppercase',
    letterSpacing: '0.5px',
    position: 'sticky',
    top: 0,
    background: '#1a1740',
  }

  return (
    <div>
      <div style={{
        background: 'rgba(255,255,255,0.03)',
        borderRadius: 12,
        border: '1px solid rgba(255,255,255,0.06)',
        overflow: 'hidden',
      }}>
        <div style={{ overflowX: 'auto', maxHeight: 600 }}>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={headerStyle}>日期</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>最高温 °C</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>最低温 °C</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>平均温 °C</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>湿度 %</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>风速 km/h</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>气压 hPa</th>
                <th style={{ ...headerStyle, textAlign: 'right' }}>观测次数</th>
              </tr>
            </thead>
            <tbody>
              {pageData.map(r => (
                <tr key={r.date} style={{ transition: 'background 0.15s' }}
                  onMouseEnter={e => e.currentTarget.style.background = 'rgba(255,255,255,0.03)'}
                  onMouseLeave={e => e.currentTarget.style.background = 'transparent'}
                >
                  <td style={{ ...cellStyle, color: '#bbb', fontWeight: 500 }}>{r.date}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#ef5350', fontWeight: 600 }}>{r.max_temp}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#4fc3f7' }}>{r.min_temp}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#aed581' }}>{r.avg_temp}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#999' }}>{r.avg_humidity ?? '-'}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#999' }}>{r.avg_wind_speed ?? '-'}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#999' }}>{r.avg_pressure ?? '-'}</td>
                  <td style={{ ...cellStyle, textAlign: 'right', color: '#666' }}>{r.observation_count}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {totalPages > 1 && (
        <div style={{
          display: 'flex',
          justifyContent: 'center',
          alignItems: 'center',
          gap: 12,
          marginTop: 16,
        }}>
          <button className="btn btn-secondary" onClick={() => setPage(p => Math.max(0, p - 1))} disabled={page === 0}>
            上一页
          </button>
          <span style={{ color: '#888', fontSize: '0.85rem' }}>
            第 {page + 1} / {totalPages} 页
          </span>
          <button className="btn btn-secondary" onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))} disabled={page >= totalPages - 1}>
            下一页
          </button>
        </div>
      )}
    </div>
  )
}
