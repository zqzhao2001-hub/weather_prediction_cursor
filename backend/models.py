from sqlalchemy import Column, Integer, Float, String, Date, DateTime, UniqueConstraint, Text
from datetime import datetime
from database import Base


class WeatherRecord(Base):
    __tablename__ = "weather_records"

    id = Column(Integer, primary_key=True, autoincrement=True)
    city = Column(String, nullable=False, index=True, default="seoul")
    date = Column(Date, nullable=False, index=True)
    max_temp = Column(Float, nullable=False)
    min_temp = Column(Float, nullable=False)
    avg_temp = Column(Float, nullable=False)
    avg_humidity = Column(Float)
    avg_wind_speed = Column(Float)
    avg_pressure = Column(Float)
    precipitation = Column(Float)
    shortwave_radiation = Column(Float)
    wind_direction = Column(Float)
    evapotranspiration = Column(Float)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("city", "date", name="uq_city_date"),
    )


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    city = Column(String, nullable=False, index=True, default="seoul")
    date = Column(Date, nullable=False, index=True)
    predicted_max_temp = Column(Float, nullable=False)
    actual_max_temp = Column(Float)
    model_version = Column(String, default="v2")
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("city", "date", "model_version", name="uq_city_date_model"),
    )


class TradingSignal(Base):
    __tablename__ = "trading_signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    city = Column(String, nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    signal_type = Column(String, nullable=False)  # BUY_HIGH / BUY_LOW / HOLD
    direction = Column(String)  # OVER / UNDER
    model_temp = Column(Float)
    polymarket_temp = Column(Float)
    spread = Column(Float)
    confidence = Column(Float)
    cv_win_rate = Column(Float)
    reasoning = Column(Text)
    executed = Column(Integer, default=0)  # 0=signal only, 1=executed
    result = Column(String)  # WIN / LOSS / PENDING
    pnl = Column(Float)  # simulated P&L
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("city", "date", "direction", name="uq_signal_city_date_dir"),
    )


class TradeExecution(Base):
    __tablename__ = "trade_executions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(Integer, index=True)
    city = Column(String, nullable=False, index=True)
    date = Column(Date, nullable=False, index=True)
    direction = Column(String)
    market_id = Column(String)
    market_question = Column(Text)
    token_id = Column(String)
    outcome = Column(String)
    order_id = Column(String)
    order_status = Column(String)
    price = Column(Float)
    size = Column(Float)
    amount_usd = Column(Float)
    confidence = Column(Float)
    model_temp = Column(Float)
    polymarket_temp = Column(Float)
    spread = Column(Float)
    result = Column(String)  # WIN / LOSS / PENDING
    actual_pnl = Column(Float)
    error_msg = Column(Text)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("city", "date", "direction", name="uq_trade_city_date_dir"),
    )


class SimTrade(Base):
    """模拟盘交易记录 — 每天 300+ 笔，含手续费"""
    __tablename__ = "sim_trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False, index=True)          # 目标日期
    city = Column(String, nullable=False, index=True)
    market_question = Column(Text)
    market_type = Column(String)       # or_higher / or_lower / range / exact
    action = Column(String)            # BUY_YES / BUY_NO
    direction = Column(String)         # OVER / UNDER
    threshold_c = Column(Float)        # 阈值温度 °C
    model_temp = Column(Float)         # 模型预测 °C
    market_price = Column(Float)       # 买入价 (0~1)
    amount_usd = Column(Float)         # 投入金额
    shares = Column(Float)             # 份数
    fee_usd = Column(Float)            # 手续费
    edge = Column(Float)               # 预期优势
    confidence = Column(Float)         # 信心度
    # 结算
    actual_temp = Column(Float)        # 实际温度
    resolved = Column(Integer, default=0)  # 0=未结算 1=已结算
    win = Column(Integer)              # 0=输 1=赢
    gross_pnl = Column(Float)          # 毛利
    net_pnl = Column(Float)            # 净利（扣手续费）
    strategy = Column(String)           # 策略名称
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("date", "city", "market_question", "action", "strategy", name="uq_sim_trade_v2"),
    )


class SimDailySummary(Base):
    """模拟盘每日汇总"""
    __tablename__ = "sim_daily_summary"

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False, unique=True, index=True)
    total_trades = Column(Integer)
    resolved_trades = Column(Integer, default=0)
    wins = Column(Integer, default=0)
    losses = Column(Integer, default=0)
    win_rate = Column(Float)
    total_invested = Column(Float)
    total_fees = Column(Float)
    gross_pnl = Column(Float)
    net_pnl = Column(Float)
    roi = Column(Float)
    cumulative_pnl = Column(Float)     # 累计净利
    created_at = Column(DateTime, default=datetime.utcnow)
