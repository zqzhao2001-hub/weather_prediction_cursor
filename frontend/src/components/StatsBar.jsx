import React from 'react'

export default function StatsBar({ stats, city }) {
  if (!stats) return null

  const cs = stats.cities?.[city]
  const items = [
    { label: '该城市数据天数', value: cs?.records || 0, color: '#667eea' },
    { label: '该城市预测数', value: cs?.predictions || 0, color: '#f093fb' },
    { label: '全局总数据', value: stats.total_records, color: '#4fc3f7' },
    { label: '城市总数', value: Object.keys(stats.cities || {}).length, color: '#aed581' },
  ]

  return (
    <div style={{
      display: 'grid',
      gridTemplateColumns: 'repeat(auto-fit, minmax(200px, 1fr))',
      gap: 16,
      marginBottom: 32,
    }}>
      {items.map(item => (
        <div key={item.label} style={{
          background: 'rgba(255,255,255,0.04)',
          borderRadius: 12,
          padding: '18px 20px',
          border: '1px solid rgba(255,255,255,0.06)',
        }}>
          <div style={{ color: '#666', fontSize: '0.8rem', marginBottom: 6 }}>{item.label}</div>
          <div style={{ color: item.color, fontSize: '1.3rem', fontWeight: 700 }}>{item.value}</div>
        </div>
      ))}
    </div>
  )
}
