import React, { useState, useEffect } from 'react'
import axios from 'axios'
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Cell,
  PieChart,
  Pie,
} from 'recharts'

const FEATURE_NAMES = {
  max_temp_lag1: '昨日最高温', max_temp_lag2: '前日最高温', max_temp_lag3: '3天前最高温',
  max_temp_lag5: '5天前最高温', max_temp_lag7: '7天前最高温', max_temp_lag14: '14天前最高温',
  min_temp_lag1: '昨日最低温',
  avg_temp_roll_3: '近3天均温', avg_temp_roll_7: '近7天均温', avg_temp_roll_14: '近14天均温', avg_temp_roll_30: '近30天均温',
  temp_range: '日温差', temp_range_roll_3: '近3天平均温差', temp_range_trend: '温差趋势',
  temp_trend_3d: '3天温度趋势', temp_trend_7d: '7天温度趋势', temp_trend_14d: '14天温度趋势',
  temp_volatility_7d: '7天温度波动', temp_volatility_14d: '14天温度波动',
  max_temp_acceleration: '温度加速度', thermal_inertia: '热惯性',
  min_temp_roll_3: '近3天最低均温', min_temp_roll_7: '近7天最低均温',
  historical_mean: '历史同期均温', historical_std: '历史同期波动', temp_above_historical: '偏离历史度',
  day_of_year: '年内日序', year_cycle_sin: '年周期(sin)', year_cycle_cos: '年周期(cos)',
  daylight_hours: '日照时长', solar_elevation_max: '最大太阳高度角',
  lag1_pressure: '昨日气压', pressure_change_1d: '气压日变化', pressure_change_3d: '气压3天变化',
  pressure_roll_7: '近7天气压', pressure_volatility_3d: '气压波动性', frontal_indicator: '锋面指标',
  humidity_roll_3: '近3天湿度', humidity_roll_7: '近7天湿度', humidity_dominance: '湿度主导因子',
  humidity_temp_ratio: '湿温比', dew_point_proxy: '露点近似', heat_index_proxy: '体感温度因子',
  humidity_change_1d: '湿度日变化', humidity_volatility_3d: '湿度波动性',
  precip_roll_3: '近3天降水', precip_roll_7: '近7天降水', lag1_precipitation: '昨日降水', precip_intensity: '降水强度',
  lag1_max_wind: '昨日最大风速', wind_dir_cos: '风向(cos)', wind_dir_sin: '风向(sin)',
  wind_chill_factor: '风寒因子', wind_persistence_3d: '风速持续性',
  wind_speed_roll_7: '近7天风速', wind_gust_factor: '阵风因子',
  radiation_roll_3: '近3天辐射', radiation_roll_7: '近7天辐射', radiation_anomaly: '辐射异常',
  lag1_radiation: '昨日辐射', lag1_evapotranspiration: '昨日蒸散发', solar_efficiency: '太阳效率',
}

const CAT_COLORS = {
  '温度惯性': '#FF8C42',
  '历史基线': '#845EC2',
  '季节/日照': '#2196F3',
  '气压系统': '#00BCD4',
  '湿度因子': '#4CAF50',
  '降水因子': '#009688',
  '风力因子': '#78909C',
  '辐射/蒸发': '#FFB300',
}

const BAR_COLORS = CAT_COLORS

function getFeatureCategory(featureName, categories) {
  for (const [cat, feats] of Object.entries(categories)) {
    if (feats.includes(featureName)) return cat
  }
  return '其他'
}

const CustomBarTooltip = ({ active, payload }) => {
  if (!active || !payload?.length) return null
  const d = payload[0].payload
  return (
    <div style={{
      background: 'rgba(15,12,41,0.95)',
      border: '1px solid rgba(255,255,255,0.15)',
      borderRadius: 8,
      padding: '10px 14px',
      fontSize: '0.85rem',
    }}>
      <p style={{ color: '#ddd', fontWeight: 600 }}>{d.displayName}</p>
      <p style={{ color: '#aaa', marginTop: 4 }}>重要性: <strong style={{ color: '#fff' }}>{d.importance}%</strong></p>
      <p style={{ color: '#888', marginTop: 2 }}>类别: {d.category}</p>
    </div>
  )
}

const RADIAN = Math.PI / 180
const renderCustomizedLabel = ({ cx, cy, midAngle, innerRadius, outerRadius, name, value }) => {
  const radius = outerRadius + 30
  const x = cx + radius * Math.cos(-midAngle * RADIAN)
  const y = cy + radius * Math.sin(-midAngle * RADIAN)
  return (
    <text x={x} y={y} fill="#ccc" textAnchor={x > cx ? 'start' : 'end'} dominantBaseline="central" fontSize={12}>
      {name} {value}%
    </text>
  )
}

export default function FeatureAnalysis({ city = 'seoul' }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    axios.get('/api/feature-analysis', { params: { city } })
      .then(res => setData(res.data))
      .catch(() => setData(null))
      .finally(() => setLoading(false))
  }, [city])

  if (loading) {
    return <div className="empty-state">加载中...</div>
  }

  if (!data) {
    return (
      <div className="empty-state">
        暂无特征分析数据。请先点击「一键爬取 & 预测」训练模型。
      </div>
    )
  }

  const barData = data.top_features.map(f => ({
    name: f.name,
    displayName: FEATURE_NAMES[f.name] || f.name,
    importance: f.importance,
    category: getFeatureCategory(f.name, data.feature_categories),
  })).reverse()

  const pieData = Object.entries(data.category_importance)
    .map(([name, value]) => ({ name, value }))
    .sort((a, b) => b.value - a.value)

  const keyFindings = [
    { text: `温度惯性是最主要的预测信号 (${data.category_importance['温度惯性'] || 0}%)`, bold: '温度惯性' },
    { text: `单一最重要因子: ${FEATURE_NAMES[data.top_features[0]?.name] || data.top_features[0]?.name} (${data.top_features[0]?.importance}%)`, bold: FEATURE_NAMES[data.top_features[0]?.name] },
    { text: `天气因子贡献 ${data.category_importance['天气因子'] || 0}%，说明降水、辐射、风速等对温度有显著影响`, bold: '天气因子' },
  ]

  return (
    <div>
      <div style={{
        background: 'rgba(255,255,255,0.04)',
        borderRadius: 16,
        padding: '28px 32px',
        border: '1px solid rgba(255,255,255,0.08)',
      }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: 12, marginBottom: 28 }}>
          <h2 style={{ color: '#e0e0e0', fontSize: '1.3rem', fontWeight: 700, margin: 0 }}>
            {data.city_name || ''}温度影响因子分析
          </h2>
          <span style={{
            background: 'linear-gradient(135deg, #667eea, #764ba2)',
            color: '#fff',
            padding: '3px 12px',
            borderRadius: 20,
            fontSize: '0.75rem',
            fontWeight: 600,
          }}>
            {data.total_features} 维特征
          </span>
          {data.region && (
            <span style={{
              background: 'rgba(255,255,255,0.08)',
              color: '#aaa',
              padding: '3px 12px',
              borderRadius: 20,
              fontSize: '0.75rem',
            }}>
              {data.region}
            </span>
          )}
          {data.climate_notes && (
            <span style={{ color: '#666', fontSize: '0.75rem' }}>{data.climate_notes}</span>
          )}
        </div>

        <div style={{
          display: 'grid',
          gridTemplateColumns: '1fr 1fr',
          gap: 32,
        }}>
          {/* 左侧: Top 15 特征柱状图 */}
          <div>
            <h3 style={{ color: '#aaa', fontSize: '0.95rem', marginBottom: 16, fontWeight: 500 }}>
              Top 20 影响因子
            </h3>
            <ResponsiveContainer width="100%" height={520}>
              <BarChart data={barData} layout="vertical" margin={{ left: 10, right: 20 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" horizontal={false} />
                <XAxis type="number" tick={{ fill: '#666', fontSize: 11 }} unit="%" />
                <YAxis
                  type="category"
                  dataKey="displayName"
                  tick={{ fill: '#bbb', fontSize: 12 }}
                  width={110}
                />
                <Tooltip content={<CustomBarTooltip />} />
                <Bar dataKey="importance" radius={[0, 4, 4, 0]} barSize={18}>
                  {barData.map((entry, idx) => (
                    <Cell key={idx} fill={BAR_COLORS[entry.category] || '#667eea'} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          {/* 右侧: 因子类别饼图 */}
          <div>
            <h3 style={{ color: '#aaa', fontSize: '0.95rem', marginBottom: 16, fontWeight: 500 }}>
              因子类别贡献占比
            </h3>
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
              <ResponsiveContainer width="100%" height={280}>
                <PieChart>
                  <Pie
                    data={pieData}
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={100}
                    paddingAngle={3}
                    dataKey="value"
                    label={renderCustomizedLabel}
                  >
                    {pieData.map((entry, idx) => (
                      <Cell key={idx} fill={CAT_COLORS[entry.name] || '#667eea'} />
                    ))}
                  </Pie>
                  <Tooltip
                    formatter={(value) => [`${value}%`, '贡献占比']}
                    contentStyle={{
                      background: 'rgba(15,12,41,0.95)',
                      border: '1px solid rgba(255,255,255,0.15)',
                      borderRadius: 8,
                      color: '#ddd',
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>

              <div style={{ display: 'flex', gap: 20, flexWrap: 'wrap', justifyContent: 'center', marginTop: 12 }}>
                {pieData.map(item => (
                  <div key={item.name} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <div style={{
                      width: 12, height: 12, borderRadius: 2,
                      background: CAT_COLORS[item.name] || '#667eea',
                    }} />
                    <span style={{ color: '#aaa', fontSize: '0.8rem' }}>
                      {item.name} {item.value}%
                    </span>
                  </div>
                ))}
              </div>
            </div>

            <div style={{
              background: 'rgba(255,255,255,0.04)',
              borderRadius: 10,
              padding: '16px 20px',
              marginTop: 24,
              border: '1px solid rgba(255,255,255,0.06)',
            }}>
              <h4 style={{ color: '#ccc', fontSize: '0.9rem', marginBottom: 12, fontWeight: 600 }}>
                关键发现
              </h4>
              {keyFindings.map((f, i) => (
                <p key={i} style={{ color: '#999', fontSize: '0.82rem', marginBottom: 6, lineHeight: 1.5 }}>
                  → {f.text}
                </p>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
