"""
模拟盘引擎 v3 — 多策略版
每天 300+ 笔：11城市 × ~30市场 × 策略路由
每笔交易标记使用了哪个策略，支持按策略对比分析

手续费: 2% taker fee on profit + $0.001 gas
"""

import math
import logging
import requests
import numpy as np
from datetime import date, timedelta, datetime
from sqlalchemy.orm import Session

from models import SimTrade, SimDailySummary, Prediction, WeatherRecord
from cities import CITY_IDS
from strategies import (
    compute_market_context, route_strategy, route_all_strategies,
    ALL_STRATEGIES,
)

logger = logging.getLogger("simulator")

GAS_PER_TRADE = 0.001
TAKER_FEE_RATE = 0.02
SIM_AMOUNT_BASE = 1.0

CITIES_GEO = {
    "seoul": (37.57, 126.98), "nyc": (40.71, -74.01), "london": (51.51, -0.13),
    "miami": (25.76, -80.19), "seattle": (47.61, -122.33), "ankara": (39.93, 32.86),
    "tokyo": (35.68, 139.69), "toronto": (43.65, -79.38), "paris": (48.86, 2.35),
    "hongkong": (22.32, 114.17), "shanghai": (31.23, 121.47),
}

CITY_UNIT = {
    "nyc": "F", "miami": "F", "seattle": "F",
    "seoul": "C", "london": "C", "ankara": "C", "tokyo": "C",
    "toronto": "C", "paris": "C", "hongkong": "C", "shanghai": "C",
}

# 各城市模型 MAE（来自 v6 训练结果）
CITY_MAE = {
    "miami": 0.60, "london": 0.72, "hongkong": 0.77, "seattle": 0.78,
    "paris": 0.83, "tokyo": 1.05, "ankara": 1.39, "seoul": 1.44,
    "shanghai": 1.52, "toronto": 1.53, "nyc": 1.96,
}


def _ncdf(x, mu, sigma):
    return 0.5 * (1 + math.erf((x - mu) / (sigma * 1.4142)))


def _fetch_actual_temp(city: str, dt: date) -> float | None:
    geo = CITIES_GEO.get(city)
    if not geo:
        return None
    try:
        r = requests.get("https://archive-api.open-meteo.com/v1/archive", params={
            "latitude": geo[0], "longitude": geo[1],
            "start_date": dt.isoformat(), "end_date": dt.isoformat(),
            "daily": "temperature_2m_max", "timezone": "auto",
        }, timeout=10)
        data = r.json()
        temps = data.get("daily", {}).get("temperature_2m_max", [])
        return round(temps[0], 1) if temps and temps[0] is not None else None
    except:
        return None


def _calc_fee(amount: float, price: float, win: bool) -> float:
    gas = GAS_PER_TRADE
    if win:
        shares = amount / price
        profit = shares * 1.0 - amount
        return round(TAKER_FEE_RATE * profit + gas, 4)
    return round(gas, 4)


def _generate_synthetic_markets(city: str, dt: date, consensus: float, std: float) -> list[dict]:
    """为一个城市生成 ~30 个合成市场"""
    unit = CITY_UNIT.get(city, "C")
    markets = []

    if unit == "F":
        consensus_f = consensus * 9 / 5 + 32
        std_f = max(2.0, std * 9 / 5)
        base = round(consensus_f)

        for offset in range(-8, 9):
            t = base + offset
            prob = max(0.01, min(0.99, math.exp(-0.5 * ((t - consensus_f) / std_f) ** 2) * 0.4))
            markets.append({
                "question": f"Will the highest temperature in {city} be {t}°F on {dt.strftime('%B %d')}?",
                "type": "exact", "threshold_c": round((t - 32) * 5 / 9, 1),
                "yes_price": round(prob, 3), "no_price": round(1 - prob, 3),
                "unit": "F", "exact_val": t,
            })
        for t in [base - 5, base - 3, base, base + 3, base + 5]:
            prob = max(0.02, min(0.98, 1 - _ncdf(t, consensus_f, std_f)))
            markets.append({
                "question": f"Will the highest temperature in {city} be {t}°F or higher on {dt.strftime('%B %d')}?",
                "type": "or_higher", "threshold_c": round((t - 32) * 5 / 9, 1),
                "yes_price": round(prob, 3), "no_price": round(1 - prob, 3),
                "unit": "F", "exact_val": t,
            })
        for t in [base - 5, base - 3, base, base + 3, base + 5]:
            prob = max(0.02, min(0.98, _ncdf(t, consensus_f, std_f)))
            markets.append({
                "question": f"Will the highest temperature in {city} be {t}°F or below on {dt.strftime('%B %d')}?",
                "type": "or_lower", "threshold_c": round((t - 32) * 5 / 9, 1),
                "yes_price": round(prob, 3), "no_price": round(1 - prob, 3),
                "unit": "F", "exact_val": t,
            })
    else:
        base = round(consensus)
        for offset in range(-6, 7):
            t = base + offset
            prob = max(0.01, min(0.99, math.exp(-0.5 * ((t - consensus) / max(1.5, std)) ** 2) * 0.4))
            markets.append({
                "question": f"Will the highest temperature in {city} be {t}°C on {dt.strftime('%B %d')}?",
                "type": "exact", "threshold_c": float(t),
                "yes_price": round(prob, 3), "no_price": round(1 - prob, 3),
                "unit": "C", "exact_val": t,
            })
        for t in [base - 4, base - 2, base, base + 2, base + 4]:
            prob = max(0.02, min(0.98, 1 - _ncdf(t, consensus, max(1.5, std))))
            markets.append({
                "question": f"Will the highest temperature in {city} be {t}°C or higher on {dt.strftime('%B %d')}?",
                "type": "or_higher", "threshold_c": float(t),
                "yes_price": round(prob, 3), "no_price": round(1 - prob, 3),
                "unit": "C", "exact_val": t,
            })
        for t in [base - 4, base - 2, base, base + 2, base + 4]:
            prob = max(0.02, min(0.98, _ncdf(t, consensus, max(1.5, std))))
            markets.append({
                "question": f"Will the highest temperature in {city} be {t}°C or below on {dt.strftime('%B %d')}?",
                "type": "or_lower", "threshold_c": float(t),
                "yes_price": round(prob, 3), "no_price": round(1 - prob, 3),
                "unit": "C", "exact_val": t,
            })

    return markets


def _resolve_market(actual_c: float, market: dict) -> bool:
    actual_in_unit = actual_c * 9 / 5 + 32 if market["unit"] == "F" else actual_c
    val = market["exact_val"]
    if market["type"] == "or_higher":
        return actual_in_unit >= val
    elif market["type"] == "or_lower":
        return actual_in_unit <= val
    else:
        return abs(actual_in_unit - val) < 0.5


def run_simulation_for_date(db: Session, target_date: date, pred_map: dict = None) -> dict:
    """
    多策略模拟盘：对每个市场用策略路由器选择最优策略
    同时记录所有策略的信号用于对比
    """
    if pred_map is None:
        pred_map = {}
        preds = db.query(Prediction).filter(Prediction.date == target_date).all()
        for p in preds:
            pred_map[p.city] = p.predicted_max_temp

    # 获取近期温度
    recent_cache = {}
    for city in CITY_IDS:
        recs = db.query(WeatherRecord.max_temp).filter(
            WeatherRecord.city == city,
            WeatherRecord.date >= target_date - timedelta(days=14),
            WeatherRecord.date < target_date,
        ).order_by(WeatherRecord.date).all()
        recent_cache[city] = [r[0] for r in recs]

    stats = {"created": 0, "resolved": 0, "invested": 0, "fees": 0,
             "gross": 0, "net": 0, "wins": 0, "losses": 0,
             "by_strategy": {}}

    for city in CITY_IDS:
        pred = pred_map.get(city)
        if pred is None:
            continue

        recent = recent_cache.get(city, [])
        mae = CITY_MAE.get(city, 2.0)

        # 合成市场
        consensus = float(np.mean(recent[-7:])) if len(recent) >= 3 else pred
        std = max(1.0, float(np.std(recent[-7:]))) if len(recent) >= 3 else 2.0
        markets = _generate_synthetic_markets(city, target_date, consensus, std)

        # 获取实际温度
        actual = _fetch_actual_temp(city, target_date)

        for m in markets:
            # 构建市场上下文
            ctx = compute_market_context(
                city=city, dt=target_date.isoformat(), market=m,
                model_temp=pred, model_mae=mae, recent_temps=recent,
            )

            # 获取所有策略的信号
            all_signals = route_all_strategies(ctx)
            if not all_signals:
                continue

            for signal in all_signals:
                price = signal.price
                action = signal.action
                amount = SIM_AMOUNT_BASE * signal.size_multiplier
                strategy_name = signal.strategy

                # 结算
                resolved = 0
                win_val = None
                g_pnl = None
                n_pnl = None
                fee = GAS_PER_TRADE

                if actual is not None:
                    resolved = 1
                    is_yes = _resolve_market(actual, m)
                    if action == "BUY_YES":
                        win_val = 1 if is_yes else 0
                    else:
                        win_val = 1 if not is_yes else 0

                    shares = amount / price
                    if win_val:
                        g_pnl = round((1.0 - price) * shares, 4)
                    else:
                        g_pnl = round(-amount, 4)
                    fee = _calc_fee(amount, price, win_val == 1)
                    n_pnl = round(g_pnl - fee, 4)

                # 去重
                exists = db.query(SimTrade).filter(
                    SimTrade.date == target_date,
                    SimTrade.city == city,
                    SimTrade.market_question == m["question"],
                    SimTrade.action == action,
                    SimTrade.strategy == strategy_name,
                ).first()
                if exists:
                    continue

                trade = SimTrade(
                    date=target_date, city=city,
                    market_question=m["question"], market_type=m["type"],
                    action=action, direction=signal.reason[:50],
                    threshold_c=m["threshold_c"], model_temp=pred,
                    market_price=price, amount_usd=amount,
                    shares=round(amount / price, 2),
                    fee_usd=fee, edge=signal.edge,
                    confidence=signal.confidence,
                    actual_temp=actual, resolved=resolved,
                    win=win_val, gross_pnl=g_pnl, net_pnl=n_pnl,
                    strategy=strategy_name,
                )
                db.add(trade)
                stats["created"] += 1
                stats["invested"] += amount
                stats["fees"] += fee

                # 按策略统计
                if strategy_name not in stats["by_strategy"]:
                    stats["by_strategy"][strategy_name] = {"n": 0, "w": 0, "l": 0, "pnl": 0}
                stats["by_strategy"][strategy_name]["n"] += 1

                if resolved:
                    stats["resolved"] += 1
                    stats["gross"] += (g_pnl or 0)
                    stats["net"] += (n_pnl or 0)
                    if win_val:
                        stats["wins"] += 1
                        stats["by_strategy"][strategy_name]["w"] += 1
                    else:
                        stats["losses"] += 1
                        stats["by_strategy"][strategy_name]["l"] += 1
                    stats["by_strategy"][strategy_name]["pnl"] += (n_pnl or 0)

    db.commit()

    # 更新每日汇总
    wr = round(stats["wins"] / (stats["wins"] + stats["losses"]) * 100, 1) if (stats["wins"] + stats["losses"]) > 0 else 0
    roi = round(stats["net"] / stats["invested"] * 100, 1) if stats["invested"] > 0 else 0

    prev = db.query(SimDailySummary).filter(SimDailySummary.date < target_date).order_by(SimDailySummary.date.desc()).first()
    cum = round((prev.cumulative_pnl if prev else 0) + stats["net"], 2)

    s = db.query(SimDailySummary).filter(SimDailySummary.date == target_date).first()
    if not s:
        s = SimDailySummary(date=target_date)
        db.add(s)
    s.total_trades = stats["created"]
    s.resolved_trades = stats["resolved"]
    s.wins = stats["wins"]
    s.losses = stats["losses"]
    s.win_rate = wr
    s.total_invested = round(stats["invested"], 2)
    s.total_fees = round(stats["fees"], 4)
    s.gross_pnl = round(stats["gross"], 2)
    s.net_pnl = round(stats["net"], 2)
    s.roi = roi
    s.cumulative_pnl = cum
    db.commit()

    # 策略汇总
    strat_summary = {}
    for sn, sv in stats["by_strategy"].items():
        total = sv["w"] + sv["l"]
        strat_summary[sn] = {
            "trades": sv["n"], "wins": sv["w"], "losses": sv["l"],
            "win_rate": round(sv["w"] / total * 100, 1) if total > 0 else 0,
            "net_pnl": round(sv["pnl"], 2),
        }

    return {
        "date": target_date.isoformat(),
        "trades_created": stats["created"],
        "trades_resolved": stats["resolved"],
        "wins": stats["wins"], "losses": stats["losses"], "win_rate": wr,
        "total_invested": round(stats["invested"], 2),
        "total_fees": round(stats["fees"], 4),
        "gross_pnl": round(stats["gross"], 2),
        "net_pnl": round(stats["net"], 2),
        "roi": roi, "cumulative_pnl": cum,
        "by_strategy": strat_summary,
    }


def resolve_pending_trades(db: Session) -> dict:
    pending = db.query(SimTrade).filter(SimTrade.resolved == 0).all()
    if not pending:
        return {"resolved": 0}

    actual_cache = {}
    count = 0
    for t in pending:
        key = (t.city, t.date)
        if key not in actual_cache:
            actual_cache[key] = _fetch_actual_temp(t.city, t.date)
        actual = actual_cache[key]
        if actual is None:
            continue

        unit = CITY_UNIT.get(t.city, "C")
        actual_in_unit = actual * 9 / 5 + 32 if unit == "F" else actual
        val = t.threshold_c if unit == "C" else t.threshold_c * 9 / 5 + 32

        if t.market_type == "or_higher":
            is_yes = actual_in_unit >= val
        elif t.market_type == "or_lower":
            is_yes = actual_in_unit <= val
        else:
            is_yes = abs(actual_in_unit - val) < 0.5

        t.actual_temp = actual
        t.resolved = 1
        t.win = 1 if (t.action == "BUY_YES" and is_yes) or (t.action == "BUY_NO" and not is_yes) else 0
        if t.win:
            t.gross_pnl = round((1.0 - t.market_price) * t.shares, 4)
        else:
            t.gross_pnl = round(-t.amount_usd, 4)
        t.fee_usd = _calc_fee(t.amount_usd, t.market_price, t.win == 1)
        t.net_pnl = round(t.gross_pnl - t.fee_usd, 4)
        count += 1

    db.commit()
    return {"resolved": count}
