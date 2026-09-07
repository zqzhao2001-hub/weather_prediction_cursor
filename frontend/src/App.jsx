import React, { useState, useEffect, useCallback } from 'react'
import axios from 'axios'
import TemperatureChart from './components/TemperatureChart'
import PredictionCard from './components/PredictionCard'
import DataTable from './components/DataTable'
import TradingSignals from './components/TradingSignals'
import ModelVerifyPanel from './components/ModelVerifyPanel'
import SimDashboard from './components/SimDashboard'
import './App.css'

const API = '/api'

export default function App() {
  const [cities, setCities] = useState([])
  const [city, setCity] = useState('seoul')
  const [history, setHistory] = useState([])
  const [predictions, setPredictions] = useState([])
  const [stats, setStats] = useState(null)
  const [loading, setLoading] = useState(false)
  const [message, setMessage] = useState('')
  const [activeTab, setActiveTab] = useState('dashboard')

  const fetchCities = useCallback(() => {
    axios.get(`${API}/cities`).then(r => setCities(r.data.cities)).catch(() => {})
  }, [])

  useEffect(() => {
    fetchCities()
    const timer = setInterval(fetchCities, 60000)
    return () => clearInterval(timer)
  }, [fetchCities])

  const fetchHistory = useCallback(async () => {
    try { setHistory((await axios.get(`${API}/history`, { params: { city, limit: 365 } })).data.records) } catch {}
  }, [city])

  const fetchPredictions = useCallback(async () => {
    try { setPredictions((await axios.get(`${API}/predict`, { params: { city, days: 7 } })).data.predictions) } catch {}
  }, [city])

  const fetchStats = useCallback(async () => {
    try { setStats((await axios.get(`${API}/stats`)).data) } catch {}
  }, [])

  const refreshAll = useCallback(() => {
    fetchHistory(); fetchPredictions(); fetchStats()
  }, [fetchHistory, fetchPredictions, fetchStats])

  useEffect(() => { refreshAll() }, [refreshAll])

  const handleScrapeAndPredict = async () => {
    setLoading(true)
    setMessage(`正在爬取 ${cities.length || 11} 个城市数据、训练模型、生成预测...`)
    try {
      const r = await axios.post(`${API}/scrape-and-predict`, null, { params: { days: 7 }, timeout: 600000 })
      const ok = Object.values(r.data.train).filter(t => t.status === 'success').length
      setMessage(`完成！${ok} 个城市模型已训练`)
      refreshAll()
    } catch (err) {
      setMessage(`错误: ${err.response?.data?.detail || err.message}`)
    } finally { setLoading(false) }
  }

  const cityObj = cities.find(c => c.id === city)
  const cityName = cityObj?.name || city
  const cityNameEn = cityObj?.name_en || ''
  const cs = stats?.cities?.[city]

  const chartData = [
    ...history.map(r => ({ date: r.date, actual_max: r.max_temp, actual_min: r.min_temp })),
    ...predictions.map(p => ({ date: p.date, predicted_max: p.predicted_max_temp })),
  ]

  return (
    <div className="app">
      <header className="app-header">
        <div className="header-content">
          <div className="title-group">
            <h1>天气预测系统</h1>
            <p className="subtitle">11 城市 · 地区差异化 ML · Open-Meteo + WU + Polymarket 三方验证</p>
          </div>
          <div className="header-actions">
            <button onClick={handleScrapeAndPredict} disabled={loading} className="btn btn-primary">
              {loading ? '处理中...' : '一键爬取 & 预测'}
            </button>
          </div>
        </div>
        {message && <div className="message-bar">{message}</div>}
      </header>

      {/* 城市选择器 - 最顶部 */}
      <div className="city-bar">
        <div className="city-bar-inner">
          {cities.map(c => (
            <button
              key={c.id}
              className={`city-tab ${city === c.id ? 'active' : ''}`}
              onClick={() => setCity(c.id)}
            >
              <span className="city-tab-name">{c.name}</span>
              <span className="city-tab-en">{c.name_en}</span>
              {c.local_time && <span className="city-tab-time">{c.local_time} {c.tz_label}</span>}
            </button>
          ))}
        </div>
      </div>

      {/* 城市信息摘要 */}
      <div className="city-hero">
        <div className="city-hero-inner">
          <div className="city-hero-left">
            <h2 className="city-hero-name">
              {cityName} <span className="city-hero-en">{cityNameEn}</span>
              {cityObj?.tz_label && <span className="city-hero-tz">{cityObj.tz_label}</span>}
            </h2>
            <div className="city-hero-stats">
              {cityObj?.local_time && (
                <>
                  <span className="hero-stat" style={{color: '#81d4fa'}}>当地 <em style={{color: '#81d4fa'}}>{cityObj.local_time}</em></span>
                  <span className="hero-stat-sep">·</span>
                  <span className="hero-stat">当地日期 <em>{cityObj.local_date}</em></span>
                  <span className="hero-stat-sep">·</span>
                </>
              )}
              <span className="hero-stat"><em>{cs?.records || 0}</em> 天历史数据</span>
              <span className="hero-stat-sep">·</span>
              <span className="hero-stat"><em>{cs?.predictions || 0}</em> 条预测</span>
              <span className="hero-stat-sep">·</span>
              <span className="hero-stat"><em>{predictions.length}</em> 天未来预测</span>
            </div>
            {cityObj?.climate_notes && (
              <div className="city-hero-climate">{cityObj.region} · {cityObj.climate_notes}</div>
            )}
          </div>
          <div className="city-hero-right">
            {predictions[0] && (
              <div className="hero-temp">
                <span className="hero-temp-label">明日预测最高温</span>
                <span className="hero-temp-value">{predictions[0].predicted_max_temp}°C</span>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* 功能 Tab — 3 大板块 */}
      <nav className="tab-nav">
        {[
          { key: 'dashboard', label: '预测总览' },
          { key: 'trading', label: '交易中心' },
          { key: 'sim', label: '模拟盘' },
          { key: 'model', label: '模型 & 验证' },
        ].map(t => (
          <button key={t.key} className={`tab-btn ${activeTab === t.key ? 'active' : ''}`} onClick={() => setActiveTab(t.key)}>
            {t.label}
          </button>
        ))}
      </nav>

      <main className="main-content">
        {/* ── 预测总览：趋势图 + 7天预测 + 历史数据 ── */}
        {activeTab === 'dashboard' && (
          <>
            <section className="section">
              <h2 className="section-title">温度趋势 & 预测</h2>
              <TemperatureChart data={chartData.slice(-60)} />
            </section>
            <section className="section">
              <h2 className="section-title">未来 7 天预测</h2>
              <div className="prediction-grid">
                {predictions.map(p => <PredictionCard key={p.date} prediction={p} />)}
                {predictions.length === 0 && <div className="empty-state">暂无预测数据，请先点击「一键爬取 & 预测」</div>}
              </div>
            </section>
            <section className="section">
              <h2 className="section-title">历史天气数据</h2>
              <DataTable records={history} />
            </section>
          </>
        )}

        {/* ── 交易中心：信号 + 自动交易 + 记录 ── */}
        {activeTab === 'trading' && (
          <section className="section"><TradingSignals /></section>
        )}

        {/* ── 模拟盘 ── */}
        {activeTab === 'sim' && (
          <SimDashboard />
        )}

        {/* ── 模型 & 验证：回测/追踪 + 影响因子 + 三方验证(含WU) ── */}
        {activeTab === 'model' && (
          <ModelVerifyPanel city={city} cityObj={cityObj} />
        )}
      </main>

      <footer className="app-footer">
        <p>数据来源：<a href="https://open-meteo.com" target="_blank" rel="noreferrer">Open-Meteo</a>
        {' | '}<a href="https://www.wunderground.com" target="_blank" rel="noreferrer">Weather Underground</a>
        {' | '}<a href="https://polymarket.com/zh/climate-science/weather" target="_blank" rel="noreferrer">Polymarket Weather</a></p>
      </footer>
    </div>
  )
}
