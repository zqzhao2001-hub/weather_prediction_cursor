import React, { useState } from 'react'
import BacktestTrack from './BacktestTrack'
import FeatureAnalysis from './FeatureAnalysis'
import CrossValidation from './CrossValidation'
import VerifyPanel from './VerifyPanel'

const subTabs = [
  { key: 'backtest', label: '回测 & 追踪' },
  { key: 'features', label: '影响因子' },
  { key: 'crosscheck', label: '三方验证' },
]

export default function ModelVerifyPanel({ city, cityObj }) {
  const [sub, setSub] = useState('backtest')

  return (
    <section className="section">
      <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 24 }}>
        <div style={{
          display: 'inline-flex', borderRadius: 30, overflow: 'hidden',
          border: '1px solid rgba(255,255,255,0.12)',
          background: 'rgba(255,255,255,0.04)',
        }}>
          {subTabs.map(t => (
            <button
              key={t.key}
              onClick={() => setSub(t.key)}
              style={{
                padding: '9px 26px', border: 'none', cursor: 'pointer',
                fontFamily: 'inherit', fontSize: '0.88rem', fontWeight: 600,
                transition: 'all 0.25s',
                background: sub === t.key
                  ? 'linear-gradient(135deg, #667eea, #764ba2)'
                  : 'transparent',
                color: sub === t.key ? '#fff' : '#999',
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {sub === 'backtest' && <BacktestTrack city={city} />}
      {sub === 'features' && <FeatureAnalysis city={city} />}
      {sub === 'crosscheck' && <CrossVerifyMerged city={city} cityObj={cityObj} />}
    </section>
  )
}

function CrossVerifyMerged({ city, cityObj }) {
  const [view, setView] = useState('cross')

  return (
    <div>
      <div style={{ display: 'flex', justifyContent: 'center', marginBottom: 20 }}>
        <div style={{
          display: 'inline-flex', borderRadius: 20, overflow: 'hidden',
          border: '1px solid rgba(255,255,255,0.08)',
          background: 'rgba(255,255,255,0.03)',
        }}>
          {[
            { key: 'cross', label: '多城市对比' },
            { key: 'wu', label: 'WU 实测验证' },
          ].map(t => (
            <button
              key={t.key}
              onClick={() => setView(t.key)}
              style={{
                padding: '7px 20px', border: 'none', cursor: 'pointer',
                fontFamily: 'inherit', fontSize: '0.8rem', fontWeight: 600,
                transition: 'all 0.2s',
                background: view === t.key ? 'rgba(102,126,234,0.2)' : 'transparent',
                color: view === t.key ? '#667eea' : '#777',
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {view === 'cross' && <CrossValidation />}
      {view === 'wu' && <VerifyPanel city={city} cityConfig={cityObj} />}
    </div>
  )
}
