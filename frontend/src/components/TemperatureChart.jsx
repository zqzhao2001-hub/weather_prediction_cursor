import React from 'react'
import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  Area,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  ReferenceLine,
} from 'recharts'

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div style={{
      background: 'rgba(15, 12, 41, 0.95)',
      border: '1px solid rgba(255,255,255,0.15)',
      borderRadius: 8,
      padding: '12px 16px',
      fontSize: '0.85rem',
    }}>
      <p style={{ color: '#aaa', marginBottom: 8, fontWeight: 600 }}>{label}</p>
      {payload.map((entry, i) => (
        <p key={i} style={{ color: entry.color, margin: '4px 0' }}>
          {entry.name}: <strong>{entry.value}°C</strong>
        </p>
      ))}
    </div>
  )
}

export default function TemperatureChart({ data }) {
  if (!data || data.length === 0) {
    return (
      <div style={{
        height: 350,
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        background: 'rgba(255,255,255,0.03)',
        borderRadius: 12,
        color: '#666',
      }}>
        暂无数据
      </div>
    )
  }

  return (
    <div style={{
      background: 'rgba(255,255,255,0.03)',
      borderRadius: 12,
      padding: '20px 10px 10px',
      border: '1px solid rgba(255,255,255,0.06)',
    }}>
      <ResponsiveContainer width="100%" height={380}>
        <ComposedChart data={data} margin={{ top: 5, right: 20, bottom: 5, left: 0 }}>
          <defs>
            <linearGradient id="actualGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#667eea" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#667eea" stopOpacity={0} />
            </linearGradient>
            <linearGradient id="predictGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="#f093fb" stopOpacity={0.3} />
              <stop offset="95%" stopColor="#f093fb" stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
          <XAxis
            dataKey="date"
            tick={{ fill: '#666', fontSize: 11 }}
            tickFormatter={v => v.slice(5)}
            interval="preserveStartEnd"
          />
          <YAxis
            tick={{ fill: '#666', fontSize: 12 }}
            unit="°C"
          />
          <Tooltip content={<CustomTooltip />} />
          <Legend
            wrapperStyle={{ fontSize: '0.85rem', color: '#999' }}
          />
          <ReferenceLine y={0} stroke="rgba(255,255,255,0.15)" strokeDasharray="5 5" />
          <Area
            type="monotone"
            dataKey="actual_max"
            name="实际最高温"
            stroke="#667eea"
            fill="url(#actualGrad)"
            strokeWidth={2}
            dot={false}
            connectNulls={false}
          />
          <Line
            type="monotone"
            dataKey="actual_min"
            name="实际最低温"
            stroke="#4fc3f7"
            strokeWidth={1.5}
            dot={false}
            strokeDasharray="4 4"
            connectNulls={false}
          />
          <Area
            type="monotone"
            dataKey="predicted_max"
            name="预测最高温"
            stroke="#f093fb"
            fill="url(#predictGrad)"
            strokeWidth={2.5}
            dot={{ r: 4, fill: '#f093fb', stroke: '#fff', strokeWidth: 1 }}
            connectNulls={false}
          />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  )
}
