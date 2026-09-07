import React from 'react'

const WEEKDAYS = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']

function getTempColor(temp) {
  if (temp <= 0) return '#4fc3f7'
  if (temp <= 10) return '#81d4fa'
  if (temp <= 20) return '#aed581'
  if (temp <= 30) return '#ffb74d'
  return '#ef5350'
}

export default function PredictionCard({ prediction }) {
  const d = new Date(prediction.date + 'T00:00:00')
  const weekday = WEEKDAYS[d.getDay()]
  const display = prediction.date.slice(5)
  const temp = prediction.predicted_max_temp
  const color = getTempColor(temp)

  return (
    <div style={{
      background: 'rgba(255,255,255,0.05)',
      borderRadius: 12,
      padding: '20px 16px',
      textAlign: 'center',
      border: '1px solid rgba(255,255,255,0.08)',
      transition: 'all 0.2s',
      cursor: 'default',
    }}
    onMouseEnter={e => {
      e.currentTarget.style.background = 'rgba(255,255,255,0.08)'
      e.currentTarget.style.transform = 'translateY(-2px)'
    }}
    onMouseLeave={e => {
      e.currentTarget.style.background = 'rgba(255,255,255,0.05)'
      e.currentTarget.style.transform = 'translateY(0)'
    }}
    >
      <div style={{ color: '#888', fontSize: '0.8rem', marginBottom: 4 }}>{display}</div>
      <div style={{ color: '#aaa', fontSize: '0.85rem', marginBottom: 12 }}>{weekday}</div>
      <div style={{
        fontSize: '2rem',
        fontWeight: 700,
        color,
        lineHeight: 1,
        marginBottom: 8,
      }}>
        {temp}°
      </div>
      <div style={{ color: '#666', fontSize: '0.75rem' }}>预测最高温</div>
    </div>
  )
}
