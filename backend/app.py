"""
天气预测系统 - 多城市版
前后端一体化：FastAPI 提供 API + 静态页面
"""

import os
import json
import asyncio
import logging
from fastapi import FastAPI, Depends, Query, HTTPException, Body
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session
from datetime import date, datetime, timedelta, timezone
from contextlib import asynccontextmanager

from database import get_db, init_db, SessionLocal
from models import WeatherRecord, Prediction, TradingSignal, TradeExecution, SimTrade, SimDailySummary
from cities import CITIES, CITY_IDS, REGION_MODEL_PARAMS
from scraper import scrape_city, scrape_all_cities
from predictor import (
    train_model, train_all_cities, predict_future, get_feature_analysis,
    build_feature_dataframe, get_city_features, _make_models, _build_time_weights,
    _clone_model, _compute_bias_correction, _select_features, _fit_with_weight,
)
import polymarket
import numpy as np
from sklearn.ensemble import GradientBoostingRegressor

logger = logging.getLogger("weather_system")

# ──────────── 定时信号生成 ────────────

SIGNAL_INTERVAL_HOURS = 2
REAL_TRADING_PAUSED = True  # 观察期：只生成信号不下单

_scheduler_state = {
    "last_run": None,
    "next_run": None,
    "interval_hours": SIGNAL_INTERVAL_HOURS,
    "is_running": False,
    "last_result": None,
    "total_runs": 0,
}

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


def city_local_now(city_id: str) -> datetime:
    """返回该城市当前本地时间 (timezone-aware datetime)"""
    offset_h = CITIES[city_id]["tz_offset"]
    tz = timezone(timedelta(hours=offset_h))
    return datetime.now(tz)


def city_local_date(city_id: str) -> date:
    """返回该城市当前本地日期"""
    return city_local_now(city_id).date()


def _calc_daily_budget(db: Session, target_date: date) -> float:
    """动态预算 = $3 基础 + 累计已结算盈利（盈利可滚动再投）"""
    from trader import DAILY_BUDGET_BASE
    resolved = db.query(TradeExecution).filter(
        TradeExecution.result.in_(("WIN", "LOSS")),
    ).all()
    net_pnl = sum(t.actual_pnl or 0 for t in resolved)
    budget = DAILY_BUDGET_BASE + max(0, net_pnl)
    return round(budget, 2)


def _calc_spent_today(db: Session, target_date: date) -> float:
    """今日已花费金额"""
    spent_rows = db.query(TradeExecution).filter(
        TradeExecution.date == target_date,
        TradeExecution.order_status.in_(("live", "matched", "delayed")),
    ).all()
    return sum(e.amount_usd or 0 for e in spent_rows)


def _run_signal_and_trade_cycle():
    """同步执行一次完整周期：生成信号 → 自动下单"""
    from trader import get_trader
    db = SessionLocal()
    try:
        tomorrow = date.today() + timedelta(days=1)
        signals = _generate_signals_for_date(db, tomorrow)
        actionable = [s for s in signals if s["signal_type"] != "HOLD"]

        trade_results = []
        t = get_trader()
        if (not REAL_TRADING_PAUSED) and t.initialized and actionable:
            budget = _calc_daily_budget(db, tomorrow)
            spent = _calc_spent_today(db, tomorrow)

            if budget - spent >= 0.3:
                trade_results = t.auto_trade_cycle(
                    signals, daily_budget=budget, spent_today=spent
                )
                _record_trade_results(db, trade_results, signals, tomorrow)

        result = {
            "date": tomorrow.isoformat(),
            "total": len(signals),
            "actionable": len(actionable),
            "cities": [s["city"] for s in actionable],
            "trades_executed": sum(1 for r in trade_results if r.get("trade_placed")),
            "trades_skipped": sum(1 for r in trade_results if r.get("skip_reason")),
            "budget": _calc_daily_budget(db, tomorrow),
            "timestamp": datetime.now().isoformat(),
            "real_trading_paused": REAL_TRADING_PAUSED,
        }
        _scheduler_state["last_result"] = result
        _scheduler_state["total_runs"] += 1
        logger.info(
            f"周期完成: {result['total']} 信号, {result['actionable']} 可操作, "
            f"{result['trades_executed']} 已下单, 预算 ${result['budget']}"
        )

        # 自动跑模拟盘（昨天的数据）
        try:
            from simulator import run_simulation_for_date, resolve_pending_trades
            yesterday = date.today() - timedelta(days=1)
            sim_r = run_simulation_for_date(db, yesterday)
            resolve_pending_trades(db)
            logger.info(f"模拟盘: {sim_r['trades_created']}笔 已结算{sim_r['trades_resolved']}笔 净利${sim_r['net_pnl']}")
        except Exception as se:
            logger.warning(f"模拟盘异常: {se}")

        return result
    except Exception as e:
        logger.error(f"周期异常: {e}")
        _scheduler_state["last_result"] = {"error": str(e), "timestamp": datetime.now().isoformat()}
        return None
    finally:
        db.close()


def _record_trade_results(db: Session, results: list, signals: list, target: date):
    """将交易结果写入数据库"""
    for r in results:
        if r.get("trade_placed"):
            sig_match = db.query(TradingSignal).filter(
                TradingSignal.city == r["city"],
                TradingSignal.date == target,
                TradingSignal.direction == r.get("direction"),
            ).first()
            order = r.get("order_result", {})
            trade_info = r.get("trade_info", {})
            existing = db.query(TradeExecution).filter(
                TradeExecution.city == r["city"],
                TradeExecution.date == target,
                TradeExecution.direction == r.get("direction"),
            ).first()
            if existing:
                existing.order_id = order.get("order_id")
                existing.order_status = order.get("status")
                existing.price = order.get("price")
                existing.size = order.get("size")
                existing.amount_usd = order.get("amount_usd")
                existing.error_msg = None
            else:
                db.add(TradeExecution(
                    signal_id=sig_match.id if sig_match else None,
                    city=r["city"], date=target,
                    direction=r.get("direction"),
                    market_id=r.get("market_id"),
                    market_question=r.get("market_question"),
                    token_id=trade_info.get("token_id", ""),
                    outcome=trade_info.get("outcome", ""),
                    order_id=order.get("order_id"),
                    order_status=order.get("status"),
                    price=order.get("price"),
                    size=order.get("size"),
                    amount_usd=order.get("amount_usd"),
                    confidence=r.get("confidence"),
                    model_temp=next((s["model_temp"] for s in signals if s["city"] == r["city"]), None),
                    polymarket_temp=next((s["polymarket_temp"] for s in signals if s["city"] == r["city"]), None),
                    spread=next((s["spread"] for s in signals if s["city"] == r["city"]), None),
                    result="PENDING",
                ))
            if sig_match:
                sig_match.executed = 1
        elif r.get("skip_reason") and r.get("city"):
            existing = db.query(TradeExecution).filter(
                TradeExecution.city == r["city"],
                TradeExecution.date == target,
                TradeExecution.direction == r.get("direction"),
            ).first()
            if not existing:
                db.add(TradeExecution(
                    city=r["city"], date=target,
                    direction=r.get("direction"),
                    order_status="skipped",
                    error_msg=r.get("skip_reason"),
                    confidence=r.get("confidence"),
                    result="SKIPPED",
                ))
    db.commit()


async def _signal_scheduler():
    """后台定时器：每 N 小时自动生成信号并执行交易"""
    await asyncio.sleep(8)
    while True:
        _scheduler_state["is_running"] = True
        _scheduler_state["last_run"] = datetime.now().isoformat()
        try:
            await asyncio.to_thread(_run_signal_and_trade_cycle)
        except Exception as e:
            logger.error(f"Scheduler error: {e}")
        _scheduler_state["is_running"] = False
        _scheduler_state["next_run"] = (
            datetime.now() + timedelta(hours=SIGNAL_INTERVAL_HOURS)
        ).isoformat()
        await asyncio.sleep(SIGNAL_INTERVAL_HOURS * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(_signal_scheduler())
    yield
    task.cancel()


app = FastAPI(title="天气预测系统", version="3.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"],
)


@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.get("/api/cities")
def list_cities():
    now_utc = datetime.now(timezone.utc)
    cities_out = []
    for cid, cfg in CITIES.items():
        offset_h = cfg["tz_offset"]
        tz = timezone(timedelta(hours=offset_h))
        local_now = now_utc.astimezone(tz)
        sign = "+" if offset_h >= 0 else ""
        cities_out.append({
            "id": cid, "name": cfg["name"], "name_en": cfg["name_en"],
            "lat": cfg["lat"], "lon": cfg["lon"],
            "tz": cfg["tz"], "tz_offset": offset_h,
            "tz_label": f"UTC{sign}{offset_h}",
            "local_time": local_now.strftime("%H:%M"),
            "local_date": local_now.strftime("%Y-%m-%d"),
            "region": cfg["region"],
            "climate_notes": cfg["climate_notes"],
        })
    return {"cities": cities_out}


@app.post("/api/scrape")
def scrape(city: str = Query(default="all"), db: Session = Depends(get_db)):
    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=729)
    if city == "all":
        results = scrape_all_cities(db, start_date, end_date)
        total = sum(results.values())
        return {"status": "success", "message": f"已保存 {total} 天数据（{len(results)} 个城市）", "details": results}
    if city not in CITIES:
        raise HTTPException(400, f"未知城市: {city}")
    count = scrape_city(db, city, start_date, end_date)
    return {"status": "success", "message": f"{CITIES[city]['name']}已保存 {count} 天数据"}


@app.post("/api/train")
def train(city: str = Query(default="all"), db: Session = Depends(get_db)):
    if city == "all":
        results = train_all_cities(db)
        ok = sum(1 for r in results.values() if r.get("status") == "success")
        return {"status": "success", "message": f"已训练 {ok}/{len(results)} 个城市", "details": results}
    if city not in CITIES:
        raise HTTPException(400, f"未知城市: {city}")
    result = train_model(db, city)
    if "error" in result:
        raise HTTPException(400, result["error"])
    return result


@app.get("/api/predict")
def predict(city: str = Query(default="seoul"), days: int = Query(default=7, ge=1, le=30), db: Session = Depends(get_db)):
    if city not in CITIES:
        raise HTTPException(400, f"未知城市: {city}")
    preds = predict_future(db, city, days)
    if not preds:
        raise HTTPException(400, "模型尚未训练或数据不足")
    return {"city": city, "city_name": CITIES[city]["name"], "predictions": preds}


@app.get("/api/predict-all")
def predict_all(days: int = Query(default=7), db: Session = Depends(get_db)):
    results = {}
    for cid in CITY_IDS:
        preds = predict_future(db, cid, days)
        if preds:
            results[cid] = {"name": CITIES[cid]["name"], "predictions": preds}
    return {"results": results}


@app.get("/api/history")
def history(city: str = Query(default="seoul"), limit: int = Query(default=90, ge=1, le=1000), db: Session = Depends(get_db)):
    records = db.query(WeatherRecord).filter(WeatherRecord.city == city).order_by(WeatherRecord.date.desc()).limit(limit).all()
    records.reverse()
    return {"city": city, "count": len(records), "records": [{
        "date": r.date.isoformat(), "max_temp": r.max_temp, "min_temp": r.min_temp,
        "avg_temp": r.avg_temp, "avg_humidity": r.avg_humidity, "avg_wind_speed": r.avg_wind_speed,
        "avg_pressure": r.avg_pressure, "precipitation": r.precipitation,
    } for r in records]}


@app.get("/api/feature-analysis")
def feature_analysis(city: str = Query(default="seoul")):
    result = get_feature_analysis(city)
    if not result:
        raise HTTPException(400, "模型尚未训练")
    return result


@app.get("/api/compare")
def compare(city: str = Query(default="seoul"), db: Session = Depends(get_db)):
    preds = db.query(Prediction).filter(Prediction.city == city).order_by(Prediction.date.desc()).limit(30).all()
    preds.reverse()
    return {"city": city, "comparisons": [{
        "date": p.date.isoformat(), "predicted_max_temp": p.predicted_max_temp,
        "actual_max_temp": p.actual_max_temp,
        "error": round(abs(p.predicted_max_temp - p.actual_max_temp), 1) if p.actual_max_temp is not None else None,
    } for p in preds]}


@app.post("/api/sync-wu")
def sync_wu(wu_data: list[dict] = Body(default=[]), city: str = Query(default="seoul"), db: Session = Depends(get_db)):
    updated = 0
    for entry in wu_data:
        d = date.fromisoformat(entry["date"])
        mt = entry.get("max_temp")
        if mt is None:
            continue
        for p in db.query(Prediction).filter(Prediction.city == city, Prediction.date == d).all():
            p.actual_max_temp = mt
            updated += 1
    db.commit()
    return {"status": "ok", "message": f"已更新 {updated} 条", "updated": updated}


@app.get("/api/stats")
def stats(db: Session = Depends(get_db)):
    city_stats = {}
    for cid in CITY_IDS:
        count = db.query(WeatherRecord).filter(WeatherRecord.city == cid).count()
        pred_count = db.query(Prediction).filter(Prediction.city == cid).count()
        city_stats[cid] = {"name": CITIES[cid]["name"], "records": count, "predictions": pred_count}
    total = sum(s["records"] for s in city_stats.values())
    return {"total_records": total, "cities": city_stats}


@app.get("/api/polymarket")
def get_polymarket(dt: str = Query(default=None)):
    if dt:
        return {"date": dt, "data": polymarket.get_all_for_date(dt)}
    return {"data": polymarket.get_all()}


@app.post("/api/polymarket")
def update_polymarket(entries: list[dict] = Body(default=[])):
    count = polymarket.bulk_update(entries)
    return {"status": "ok", "updated": count}


@app.get("/api/cross-validate")
def cross_validate(dt: str = Query(default=None), db: Session = Depends(get_db)):
    if not dt:
        dt = date.today().isoformat()
    target = date.fromisoformat(dt)
    pm_data = polymarket.get_all_for_date(dt)

    now_utc = datetime.now(timezone.utc)
    results = []
    for cid in CITY_IDS:
        cfg = CITIES[cid]
        offset_h = cfg["tz_offset"]
        tz = timezone(timedelta(hours=offset_h))
        local_now = now_utc.astimezone(tz)
        sign = "+" if offset_h >= 0 else ""

        pred = db.query(Prediction).filter(
            Prediction.city == cid, Prediction.date == target
        ).first()
        pm = pm_data.get(cid)

        local_date = local_now.date()
        if target > local_date:
            date_status = "future"
        elif target == local_date:
            date_status = "today"
        else:
            date_status = "past"

        entry = {
            "city": cid,
            "city_name": cfg["name"],
            "city_name_en": cfg["name_en"],
            "date": dt,
            "tz_label": f"UTC{sign}{offset_h}",
            "tz_offset": offset_h,
            "local_time": local_now.strftime("%H:%M"),
            "local_date": local_date.isoformat(),
            "date_status": date_status,
            "our_prediction": pred.predicted_max_temp if pred else None,
            "wu_actual": pred.actual_max_temp if pred else None,
            "polymarket_consensus": pm["consensus_temp"] if pm else None,
            "polymarket_confidence": pm["confidence"] if pm else None,
            "polymarket_volume": pm["volume"] if pm else None,
        }
        if entry["our_prediction"] is not None and entry["polymarket_consensus"] is not None:
            entry["diff_vs_polymarket"] = round(entry["our_prediction"] - entry["polymarket_consensus"], 1)
        if entry["wu_actual"] is not None and entry["our_prediction"] is not None:
            entry["diff_vs_wu"] = round(entry["our_prediction"] - entry["wu_actual"], 1)
        if entry["wu_actual"] is not None and entry["polymarket_consensus"] is not None:
            entry["pm_vs_wu"] = round(entry["polymarket_consensus"] - entry["wu_actual"], 1)
        results.append(entry)
    return {"date": dt, "results": results}


@app.post("/api/sync-wu-all")
def sync_wu_all(all_wu_data: dict = Body(default={}), db: Session = Depends(get_db)):
    total = 0
    for city_id, wu_entries in all_wu_data.items():
        for entry in wu_entries:
            d = date.fromisoformat(entry["date"])
            mt = entry.get("max_temp")
            if mt is None:
                continue
            for p in db.query(Prediction).filter(Prediction.city == city_id, Prediction.date == d).all():
                p.actual_max_temp = mt
                total += 1
    db.commit()
    return {"status": "ok", "updated": total}


@app.get("/api/backtest")
def backtest(
    city: str = Query(default="seoul"),
    test_days: int = Query(default=30, ge=7, le=180),
    db: Session = Depends(get_db),
):
    if city not in CITIES:
        raise HTTPException(400, f"未知城市: {city}")
    cfg = CITIES[city]
    region = cfg["region"]

    records = db.query(WeatherRecord).filter(WeatherRecord.city == city).order_by(WeatherRecord.date).all()
    if len(records) < test_days + 60:
        raise HTTPException(400, f"数据不足: 需要 {test_days + 60} 天, 仅有 {len(records)} 天")

    all_feature_cols = get_city_features(city)
    df = build_feature_dataframe(records, city)
    df = df.dropna(subset=all_feature_cols + ["max_temp"])

    split_idx = len(df) - test_days
    train_df = df.iloc[:split_idx]
    test_df = df.iloc[split_idx:]

    X_train_all = train_df[all_feature_cols].values
    y_train = train_df["max_temp"].values
    sample_weight = _build_time_weights(len(y_train), half_life=200.0)

    ref_model = GradientBoostingRegressor(
        n_estimators=150, max_depth=4, learning_rate=0.1,
        random_state=42, subsample=0.8,
    )
    selected = _select_features(X_train_all, y_train, all_feature_cols, ref_model)

    X_train = train_df[selected].values
    X_test = test_df[selected].values
    y_test = test_df["max_temp"].values

    models = _make_models(region)
    trained_models = {}
    for name, model in models.items():
        m = _clone_model(model)
        _fit_with_weight(m, X_train, y_train, sample_weight)
        trained_models[name] = m

    y_pred_train = np.zeros(len(y_train))
    y_pred_each = {}
    for name, m in trained_models.items():
        p = m.predict(X_train)
        y_pred_train += p
        y_pred_each[name] = m.predict(X_test)
    y_pred_train /= len(trained_models)

    # 按 ±1°C 胜率给模型加权
    model_weights = {}
    for name in trained_models:
        cv_err = np.abs(y_pred_each[name][:min(14, len(y_test))] - y_test[:min(14, len(y_test))])
        w1 = float(np.mean(cv_err <= 1)) * 2 + float(np.mean(cv_err <= 2))
        model_weights[name] = max(w1, 0.1)
    w_sum = sum(model_weights.values())
    model_weights = {k: v / w_sum for k, v in model_weights.items()}

    y_pred = np.zeros(len(y_test))
    for name in trained_models:
        y_pred += y_pred_each[name] * model_weights[name]

    bias = _compute_bias_correction(y_train, y_pred_train / len(trained_models) * 3, window=14)
    y_pred -= bias

    errors = y_pred - y_test
    abs_errors = np.abs(errors)
    mae = round(float(np.mean(abs_errors)), 2)
    rmse = round(float(np.sqrt(np.mean(errors ** 2))), 2)
    within_1 = int(np.sum(abs_errors <= 1))
    within_2 = int(np.sum(abs_errors <= 2))

    daily = []
    for i, (_, row) in enumerate(test_df.iterrows()):
        daily.append({
            "date": row["date"].isoformat(),
            "actual": round(float(y_test[i]), 1),
            "predicted": round(float(y_pred[i]), 1),
            "error": round(float(errors[i]), 1),
        })

    return {
        "city": city,
        "city_name": cfg["name"],
        "region": region,
        "test_days": len(daily),
        "train_days": split_idx,
        "n_features": len(selected),
        "model_weights": {k: round(v, 3) for k, v in model_weights.items()},
        "bias_correction": bias,
        "metrics": {
            "mae": mae, "rmse": rmse,
            "within_1c": within_1, "within_1c_pct": round(within_1 / len(daily) * 100, 1),
            "within_2c": within_2, "within_2c_pct": round(within_2 / len(daily) * 100, 1),
            "max_error": round(float(np.max(abs_errors)), 1),
            "bias": round(float(np.mean(errors)), 2),
        },
        "daily": daily,
    }


@app.get("/api/realtime-predictions")
def realtime_predictions(city: str = Query(default="seoul"), db: Session = Depends(get_db)):
    if city not in CITIES:
        raise HTTPException(400, f"未知城市: {city}")
    cfg = CITIES[city]
    local_now = city_local_now(city)
    today = local_now.date()

    preds = db.query(Prediction).filter(
        Prediction.city == city,
        Prediction.date >= today - timedelta(days=3),
        Prediction.date <= today + timedelta(days=7),
    ).order_by(Prediction.date).all()

    recent = db.query(WeatherRecord).filter(
        WeatherRecord.city == city,
        WeatherRecord.date >= today - timedelta(days=7),
    ).order_by(WeatherRecord.date).all()

    offset_h = cfg["tz_offset"]
    sign = "+" if offset_h >= 0 else ""
    return {
        "city": city,
        "city_name": cfg["name"],
        "wu_station": cfg["wu_station"],
        "tz": cfg["tz"],
        "tz_offset": offset_h,
        "tz_label": f"UTC{sign}{offset_h}",
        "local_time": local_now.strftime("%Y-%m-%d %H:%M"),
        "local_date": today.isoformat(),
        "server_date": date.today().isoformat(),
        "predictions": [{
            "date": p.date.isoformat(),
            "predicted_max_temp": p.predicted_max_temp,
            "actual_max_temp": p.actual_max_temp,
            "is_past": p.date < today,
            "is_today": p.date == today,
        } for p in preds],
        "recent_weather": [{
            "date": r.date.isoformat(),
            "max_temp": r.max_temp, "min_temp": r.min_temp,
            "avg_temp": r.avg_temp, "avg_humidity": r.avg_humidity,
            "avg_wind_speed": r.avg_wind_speed,
        } for r in recent],
    }


# ──────────── 交易信号 ────────────

def _fetch_pm_consensus(city_id: str, target_date: date):
    """从 Polymarket API 实时获取某城市的市场共识温度（概率加权平均）"""
    from trader import get_trader, _parse_temp_from_question
    t = get_trader()
    event = t.fetch_weather_event(city_id, target_date)
    if not event:
        return None, None

    markets = event.get("markets", [])
    weighted_sum = 0.0
    total_weight = 0.0

    for m in markets:
        question = m.get("question", "")
        info = _parse_temp_from_question(question)

        prices_raw = m.get("outcomePrices", "[]")
        if isinstance(prices_raw, str):
            try:
                prices = [float(p) for p in json.loads(prices_raw)]
            except (json.JSONDecodeError, ValueError, TypeError):
                continue
        elif isinstance(prices_raw, list):
            try:
                prices = [float(p) for p in prices_raw]
            except (ValueError, TypeError):
                continue
        else:
            continue

        if not prices or info["exact"] is None:
            continue

        yes_price = prices[0]
        temp = info["exact"]

        if info["unit"] == "F":
            temp = (temp - 32) * 5 / 9

        if info["has_or_higher"] or info["has_or_lower"]:
            continue

        if yes_price > 0.01:
            weighted_sum += temp * yes_price
            total_weight += yes_price

    if total_weight > 0.1:
        consensus = round(weighted_sum / total_weight, 1)
        n_normal = max(len(markets) - 2, 1)
        conf = round(min(total_weight / n_normal * 100, 90), 1)
        polymarket.update_city_date(city_id, target_date.isoformat(), consensus, conf)
        return consensus, conf

    return None, None


def _generate_signals_for_date(db: Session, target_date: date) -> list[dict]:
    """基于模型预测 vs Polymarket 共识的价差生成交易信号"""
    dt_str = target_date.isoformat()
    pm_data = polymarket.get_all_for_date(dt_str)
    signals = []

    for cid in CITY_IDS:
        cfg = CITIES[cid]
        pred = db.query(Prediction).filter(
            Prediction.city == cid, Prediction.date == target_date
        ).first()
        if not pred:
            continue

        pm = pm_data.get(cid)
        pm_temp = pm.get("consensus_temp") if pm else None
        pm_conf = pm.get("confidence") if pm else None

        if pm_temp is None:
            try:
                pm_temp, pm_conf = _fetch_pm_consensus(cid, target_date)
            except Exception as e:
                logger.warning(f"获取 {cid} PM 共识失败: {e}")

        if pm_temp is None:
            continue

        model_temp = pred.predicted_max_temp

        spread = round(model_temp - pm_temp, 1)
        abs_spread = abs(spread)

        # 从保存的模型中获取该城市的 CV 胜率
        from predictor import _model_path, MODEL_VERSION
        import joblib
        cv_w1 = 50.0
        model_path = _model_path(cid)
        if os.path.exists(model_path):
            saved = joblib.load(model_path)
            cv_res = saved.get("cv_results", {})
            if cv_res:
                best = min(cv_res.values(), key=lambda x: x["mae"])
                cv_w1 = best.get("within_1c", 50.0)

        # 信号生成逻辑: 价差越大 + 模型胜率越高 = 信心越强
        confidence = 0
        signal_type = "HOLD"
        direction = None
        reasoning_parts = []

        if abs_spread >= 1.5:
            base_conf = min(abs_spread * 15, 50)
            model_conf = cv_w1 * 0.5
            confidence = round(min(base_conf + model_conf, 95), 1)

            if spread > 0:
                direction = "OVER"
                signal_type = "BUY_HIGH"
                reasoning_parts.append(f"模型预测 {model_temp}°C 高于 PM 共识 {pm_temp}°C")
                reasoning_parts.append(f"价差 +{abs_spread}°C, 建议买 OVER (高于)")
            else:
                direction = "UNDER"
                signal_type = "BUY_LOW"
                reasoning_parts.append(f"模型预测 {model_temp}°C 低于 PM 共识 {pm_temp}°C")
                reasoning_parts.append(f"价差 -{abs_spread}°C, 建议买 UNDER (低于)")

            reasoning_parts.append(f"模型 ±1°C CV 胜率: {cv_w1:.1f}%")
            if pm_conf:
                if pm_conf < 60:
                    confidence += 5
                    reasoning_parts.append(f"PM 市场置信度仅 {pm_conf}%, 市场不确定性高, 套利空间大")
                elif pm_conf > 85:
                    confidence -= 10
                    reasoning_parts.append(f"PM 市场置信度 {pm_conf}%, 市场较确定, 需谨慎")
        elif abs_spread >= 0.5:
            confidence = round(abs_spread * 10 + cv_w1 * 0.2, 1)
            signal_type = "HOLD"
            direction = "OVER" if spread > 0 else "UNDER"
            reasoning_parts.append(f"价差 {spread:+.1f}°C 偏小, 风险收益比不足, 建议观望")
        else:
            confidence = 10
            signal_type = "HOLD"
            reasoning_parts.append(f"模型与 PM 共识接近 (差 {spread:+.1f}°C), 无套利机会")

        confidence = max(5, min(95, confidence))
        reasoning = " | ".join(reasoning_parts)

        sig = {
            "city": cid,
            "city_name": cfg["name"],
            "city_name_en": cfg["name_en"],
            "date": dt_str,
            "signal_type": signal_type,
            "direction": direction,
            "model_temp": model_temp,
            "polymarket_temp": pm_temp,
            "spread": spread,
            "confidence": confidence,
            "cv_win_rate": round(cv_w1, 1),
            "reasoning": reasoning,
        }
        signals.append(sig)

        existing = db.query(TradingSignal).filter(
            TradingSignal.city == cid,
            TradingSignal.date == target_date,
            TradingSignal.direction == direction,
        ).first()
        if not existing:
            db.add(TradingSignal(
                city=cid, date=target_date,
                signal_type=signal_type, direction=direction,
                model_temp=model_temp, polymarket_temp=pm_temp,
                spread=spread, confidence=confidence,
                cv_win_rate=cv_w1, reasoning=reasoning,
            ))
    db.commit()

    signals.sort(key=lambda s: s["confidence"], reverse=True)
    return signals


@app.get("/api/signals")
def get_signals(dt: str = Query(default=None), db: Session = Depends(get_db)):
    if not dt:
        dt = (date.today() + timedelta(days=1)).isoformat()
    target = date.fromisoformat(dt)
    signals = _generate_signals_for_date(db, target)
    actionable = [s for s in signals if s["signal_type"] != "HOLD"]
    return {
        "date": dt,
        "total": len(signals),
        "actionable": len(actionable),
        "signals": signals,
        "best_pick": actionable[0] if actionable else None,
    }


@app.get("/api/signals/history")
def signal_history(limit: int = Query(default=50, ge=1, le=200), db: Session = Depends(get_db)):
    sigs = db.query(TradingSignal).order_by(
        TradingSignal.date.desc(), TradingSignal.confidence.desc()
    ).limit(limit).all()
    return {"signals": [{
        "id": s.id, "city": s.city, "date": s.date.isoformat(),
        "signal_type": s.signal_type, "direction": s.direction,
        "model_temp": s.model_temp, "polymarket_temp": s.polymarket_temp,
        "spread": s.spread, "confidence": s.confidence,
        "cv_win_rate": s.cv_win_rate, "reasoning": s.reasoning,
        "executed": s.executed, "result": s.result, "pnl": s.pnl,
        "created_at": s.created_at.isoformat() if s.created_at else None,
    } for s in sigs]}


@app.post("/api/signals/{signal_id}/resolve")
def resolve_signal(signal_id: int, result: str = Query(...), actual_temp: float = Query(default=None), db: Session = Depends(get_db)):
    sig = db.query(TradingSignal).filter(TradingSignal.id == signal_id).first()
    if not sig:
        raise HTTPException(404, "信号不存在")
    sig.result = result
    if actual_temp is not None and sig.polymarket_temp is not None:
        if sig.direction == "OVER":
            sig.pnl = 1.0 if actual_temp > sig.polymarket_temp else -1.0
        elif sig.direction == "UNDER":
            sig.pnl = 1.0 if actual_temp < sig.polymarket_temp else -1.0
    db.commit()
    return {"status": "ok", "signal_id": signal_id, "result": result, "pnl": sig.pnl}


@app.get("/api/signals/stats")
def signal_stats(db: Session = Depends(get_db)):
    all_sigs = db.query(TradingSignal).filter(TradingSignal.signal_type != "HOLD").all()
    resolved = [s for s in all_sigs if s.result is not None]
    wins = sum(1 for s in resolved if s.result == "WIN")
    total_pnl = sum(s.pnl or 0 for s in resolved)
    return {
        "total_signals": len(all_sigs),
        "resolved": len(resolved),
        "wins": wins,
        "win_rate": round(wins / len(resolved) * 100, 1) if resolved else 0,
        "total_pnl": round(total_pnl, 2),
        "pending": len(all_sigs) - len(resolved),
    }


# ──────────── 定时任务 ────────────

@app.get("/api/scheduler/status")
def scheduler_status():
    """定时信号生成状态"""
    return {**_scheduler_state}


@app.post("/api/scheduler/trigger")
def scheduler_trigger(db: Session = Depends(get_db)):
    """手动触发一次信号生成"""
    tomorrow = date.today() + timedelta(days=1)
    signals = _generate_signals_for_date(db, tomorrow)
    actionable = [s for s in signals if s["signal_type"] != "HOLD"]
    _scheduler_state["last_run"] = datetime.now().isoformat()
    _scheduler_state["next_run"] = (
        datetime.now() + timedelta(hours=SIGNAL_INTERVAL_HOURS)
    ).isoformat()
    _scheduler_state["total_runs"] = _scheduler_state.get("total_runs", 0) + 1
    result = {
        "date": tomorrow.isoformat(),
        "total": len(signals),
        "actionable": len(actionable),
        "cities": [s["city"] for s in actionable],
        "timestamp": datetime.now().isoformat(),
    }
    _scheduler_state["last_result"] = result
    return {
        "date": tomorrow.isoformat(),
        "total": len(signals),
        "actionable": len(actionable),
        "signals": signals,
        "best_pick": actionable[0] if actionable else None,
    }


# ──────────── 自动交易 ────────────

@app.get("/api/trade/status")
def trade_status(db: Session = Depends(get_db)):
    """交易引擎状态（含动态预算）"""
    from trader import get_trader
    t = get_trader()
    tomorrow = date.today() + timedelta(days=1)
    budget = _calc_daily_budget(db, tomorrow)
    spent = _calc_spent_today(db, tomorrow)
    status = t.get_status(daily_budget=budget)
    status["budget_spent_today"] = round(spent, 2)
    status["budget_remaining"] = round(budget - spent, 2)
    status["real_trading_paused"] = REAL_TRADING_PAUSED
    return status


@app.post("/api/trade/execute")
def trade_execute(
    dt: str = Query(default=None),
    db: Session = Depends(get_db),
):
    """手动触发自动交易：生成信号 → 搜索市场 → 下单"""
    from trader import get_trader
    t = get_trader()
    if REAL_TRADING_PAUSED:
        raise HTTPException(403, "实盘交易已暂停（PAUSED）")
    if not t.initialized:
        raise HTTPException(400, f"交易引擎未初始化: {t.error}")

    if not dt:
        dt = (date.today() + timedelta(days=1)).isoformat()
    target = date.fromisoformat(dt)

    signals = _generate_signals_for_date(db, target)
    budget = _calc_daily_budget(db, target)
    spent = _calc_spent_today(db, target)

    results = t.auto_trade_cycle(signals, daily_budget=budget, spent_today=spent)
    _record_trade_results(db, results, signals, target)

    return {
        "date": dt,
        "total_signals": len(signals),
        "executed": sum(1 for r in results if r.get("trade_placed")),
        "skipped": sum(1 for r in results if not r.get("trade_placed")),
        "budget": budget,
        "budget_spent": spent,
        "results": results,
    }


@app.get("/api/trade/history")
def trade_history(
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """交易执行历史"""
    trades = db.query(TradeExecution).order_by(
        TradeExecution.created_at.desc()
    ).limit(limit).all()
    return {"trades": [{
        "id": t.id,
        "signal_id": t.signal_id,
        "city": t.city,
        "date": t.date.isoformat() if t.date else None,
        "direction": t.direction,
        "market_id": t.market_id,
        "market_question": t.market_question,
        "outcome": t.outcome,
        "order_id": t.order_id,
        "order_status": t.order_status,
        "price": t.price,
        "size": t.size,
        "amount_usd": t.amount_usd,
        "confidence": t.confidence,
        "model_temp": t.model_temp,
        "polymarket_temp": t.polymarket_temp,
        "spread": t.spread,
        "result": t.result,
        "actual_pnl": t.actual_pnl,
        "error_msg": t.error_msg,
        "created_at": t.created_at.isoformat() if t.created_at else None,
    } for t in trades]}


@app.get("/api/trade/positions")
def trade_positions():
    """当前 Polymarket 持仓"""
    from trader import get_trader
    t = get_trader()
    if not t.initialized:
        return {"positions": [], "error": t.error}
    return {"positions": t.get_positions()}


@app.post("/api/trade/cancel-all")
def trade_cancel_all():
    """取消所有挂单"""
    from trader import get_trader
    t = get_trader()
    return t.cancel_all()


@app.get("/api/trade/search-market")
def trade_search_market(
    city: str = Query(default="seoul"),
    dt: str = Query(default=None),
    pred_temp: float = Query(default=None),
):
    """搜索指定城市/日期的 Polymarket 天气市场"""
    from trader import get_trader
    t = get_trader()
    if not dt:
        dt = (date.today() + timedelta(days=1)).isoformat()
    target = date.fromisoformat(dt)
    event = t.fetch_weather_event(city, target)
    if not event:
        return {"city": city, "date": dt, "found": False, "slug": t._build_event_slug(city, target)}

    markets = t.search_weather_markets(city, target)

    trade_suggestion = None
    if pred_temp is not None:
        parsed = t.parse_event_markets(event, pred_temp)
        best = t.determine_best_trade(parsed, pred_temp, 70)
        if best:
            trade_suggestion = {
                "action": best["action"],
                "price": best["price"],
                "temp_c": best["temp_c"],
                "question": best["question"][:100],
                "reason": best["reason"],
                "ev": round(best["ev"], 3),
            }

    return {
        "city": city,
        "date": dt,
        "found": True,
        "event_id": event.get("id"),
        "event_title": event.get("title"),
        "markets_count": len(markets),
        "markets": markets,
        "trade_suggestion": trade_suggestion,
    }


@app.get("/api/trade/stats")
def trade_stats(db: Session = Depends(get_db)):
    """交易统计"""
    all_trades = db.query(TradeExecution).filter(
        TradeExecution.order_status.notin_(["skipped"])
    ).all()
    pending = [t for t in all_trades if t.result == "PENDING"]
    resolved = [t for t in all_trades if t.result in ("WIN", "LOSS")]
    wins = [t for t in resolved if t.result == "WIN"]
    total_invested = sum(t.amount_usd or 0 for t in all_trades)
    total_pnl = sum(t.actual_pnl or 0 for t in resolved)

    return {
        "total_trades": len(all_trades),
        "pending": len(pending),
        "resolved": len(resolved),
        "wins": len(wins),
        "win_rate": round(len(wins) / len(resolved) * 100, 1) if resolved else 0,
        "total_invested": round(total_invested, 2),
        "total_pnl": round(total_pnl, 2),
        "roi": round(total_pnl / total_invested * 100, 1) if total_invested > 0 else 0,
    }


@app.post("/api/scrape-and-predict")
def scrape_and_predict(days: int = Query(default=7), db: Session = Depends(get_db)):
    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=729)
    scrape_results = scrape_all_cities(db, start_date, end_date)
    train_results = train_all_cities(db)
    pred_results = {}
    for cid in CITY_IDS:
        if train_results.get(cid, {}).get("status") == "success":
            preds = predict_future(db, cid, days)
            if preds:
                pred_results[cid] = {"name": CITIES[cid]["name"], "predictions": preds}
    return {"scrape": scrape_results, "train": train_results, "predictions": pred_results}


# ──────────── 模拟盘 API ────────────

@app.post("/api/sim/run")
def sim_run(dt: str = Query(None), days_back: int = Query(1), db: Session = Depends(get_db)):
    """跑模拟盘：指定日期或回溯多天"""
    from simulator import run_simulation_for_date
    results = []
    if dt:
        target = date.fromisoformat(dt)
        r = run_simulation_for_date(db, target)
        results.append(r)
    else:
        for i in range(days_back):
            target = date.today() - timedelta(days=i + 1)
            r = run_simulation_for_date(db, target)
            results.append(r)
    return {"results": results, "total_days": len(results)}


@app.get("/api/sim/summary")
def sim_summary(limit: int = Query(30), db: Session = Depends(get_db)):
    """模拟盘每日汇总"""
    summaries = db.query(SimDailySummary).order_by(
        SimDailySummary.date.desc()
    ).limit(limit).all()
    return [{
        "date": s.date.isoformat(),
        "total_trades": s.total_trades,
        "resolved": s.resolved_trades,
        "wins": s.wins, "losses": s.losses,
        "win_rate": s.win_rate,
        "invested": s.total_invested,
        "fees": s.total_fees,
        "gross_pnl": s.gross_pnl,
        "net_pnl": s.net_pnl,
        "roi": s.roi,
        "cumulative_pnl": s.cumulative_pnl,
    } for s in summaries]


@app.get("/api/sim/trades")
def sim_trades(dt: str = Query(None), city: str = Query(None),
               limit: int = Query(100), offset: int = Query(0),
               db: Session = Depends(get_db)):
    """模拟盘交易明细"""
    q = db.query(SimTrade)
    if dt:
        q = q.filter(SimTrade.date == date.fromisoformat(dt))
    if city:
        q = q.filter(SimTrade.city == city)
    total = q.count()
    trades = q.order_by(SimTrade.id.desc()).offset(offset).limit(limit).all()
    return {
        "total": total,
        "trades": [{
            "id": t.id, "date": t.date.isoformat(), "city": t.city,
            "market_question": t.market_question, "market_type": t.market_type,
            "action": t.action, "direction": t.direction,
            "threshold_c": t.threshold_c, "model_temp": t.model_temp,
            "market_price": t.market_price, "amount": t.amount_usd,
            "shares": t.shares, "fee": t.fee_usd,
            "edge": t.edge, "confidence": t.confidence,
            "actual_temp": t.actual_temp, "resolved": t.resolved,
            "win": t.win, "gross_pnl": t.gross_pnl, "net_pnl": t.net_pnl,
        } for t in trades],
    }


@app.get("/api/sim/stats")
def sim_stats(db: Session = Depends(get_db)):
    """模拟盘总体统计"""
    from sqlalchemy import func
    total = db.query(SimTrade).count()
    resolved = db.query(SimTrade).filter(SimTrade.resolved == 1).count()
    wins = db.query(SimTrade).filter(SimTrade.win == 1).count()
    losses = db.query(SimTrade).filter(SimTrade.win == 0, SimTrade.resolved == 1).count()
    invested = db.query(func.sum(SimTrade.amount_usd)).scalar() or 0
    fees = db.query(func.sum(SimTrade.fee_usd)).filter(SimTrade.resolved == 1).scalar() or 0
    gross = db.query(func.sum(SimTrade.gross_pnl)).filter(SimTrade.resolved == 1).scalar() or 0
    net = db.query(func.sum(SimTrade.net_pnl)).filter(SimTrade.resolved == 1).scalar() or 0

    # 按城市
    by_city = db.query(
        SimTrade.city,
        func.count(SimTrade.id),
        func.sum(SimTrade.win),
        func.sum(SimTrade.net_pnl),
    ).filter(SimTrade.resolved == 1).group_by(SimTrade.city).all()

    # 按市场类型
    by_type = db.query(
        SimTrade.market_type,
        func.count(SimTrade.id),
        func.sum(SimTrade.win),
        func.sum(SimTrade.net_pnl),
    ).filter(SimTrade.resolved == 1).group_by(SimTrade.market_type).all()

    return {
        "total_trades": total, "resolved": resolved,
        "wins": wins, "losses": losses,
        "win_rate": round(wins / resolved * 100, 1) if resolved else 0,
        "total_invested": round(invested, 2),
        "total_fees": round(fees, 4),
        "gross_pnl": round(gross, 2),
        "net_pnl": round(net, 2),
        "roi": round(net / invested * 100, 1) if invested else 0,
        "by_city": {
            row[0]: {"trades": row[1], "wins": int(row[2] or 0),
                     "win_rate": round(int(row[2] or 0) / row[1] * 100, 1) if row[1] else 0,
                     "net_pnl": round(float(row[3] or 0), 2)}
            for row in by_city
        },
        "by_type": {
            row[0]: {"trades": row[1], "wins": int(row[2] or 0),
                     "win_rate": round(int(row[2] or 0) / row[1] * 100, 1) if row[1] else 0,
                     "net_pnl": round(float(row[3] or 0), 2)}
            for row in by_type
        },
    }


@app.post("/api/sim/resolve")
def sim_resolve(db: Session = Depends(get_db)):
    """结算所有未结算的模拟盘交易"""
    from simulator import resolve_pending_trades
    return resolve_pending_trades(db)


# ──────────── 静态文件 ────────────

if os.path.isdir(STATIC_DIR):
    app.mount("/assets", StaticFiles(directory=os.path.join(STATIC_DIR, "assets")), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        fp = os.path.join(STATIC_DIR, full_path)
        if full_path and os.path.isfile(fp):
            return FileResponse(fp)
        return FileResponse(os.path.join(STATIC_DIR, "index.html"))


if __name__ == "__main__":
    import uvicorn
    print("=" * 50)
    print("  天气预测系统（多城市版）")
    print("  打开浏览器访问: http://localhost:8000")
    print("=" * 50)
    uvicorn.run(app, host="0.0.0.0", port=8000)
