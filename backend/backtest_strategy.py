"""
交易策略回测：用历史预测 + 历史PM市场价格 + 实际温度 模拟交易
"""
import json, re, requests
from datetime import date, timedelta
from collections import defaultdict

# ── 城市配置 ──
CITIES_GEO = {
    "seoul": (37.57, 126.98), "nyc": (40.71, -74.01), "london": (51.51, -0.13),
    "miami": (25.76, -80.19), "seattle": (47.61, -122.33), "ankara": (39.93, 32.86),
    "tokyo": (35.68, 139.69), "toronto": (43.65, -79.38), "paris": (48.86, 2.35),
    "hongkong": (22.32, 114.17), "shanghai": (31.23, 121.47),
}

# ── 1. 获取实际最高温度 ──
def fetch_actual_temps(start: date, end: date) -> dict:
    """从 Open-Meteo 获取各城市实际最高温度"""
    actuals = {}
    for cid, (lat, lon) in CITIES_GEO.items():
        try:
            r = requests.get("https://archive-api.open-meteo.com/v1/archive", params={
                "latitude": lat, "longitude": lon,
                "start_date": start.isoformat(), "end_date": end.isoformat(),
                "daily": "temperature_2m_max", "timezone": "auto",
            }, timeout=15)
            data = r.json()
            dates = data.get("daily", {}).get("time", [])
            temps = data.get("daily", {}).get("temperature_2m_max", [])
            for d, t in zip(dates, temps):
                if t is not None:
                    actuals[(cid, d)] = round(t, 1)
        except Exception as e:
            print(f"  {cid} 实际温度获取失败: {e}")
    return actuals


# ── 2. 解析市场问题 ──
def parse_question(q: str) -> dict:
    q_lower = q.lower()
    info = {"unit": "C", "exact": None, "low": None, "high": None,
            "has_or_higher": False, "has_or_lower": False}
    if "°f" in q_lower or "°f" in q:
        info["unit"] = "F"
    if "or higher" in q_lower or "or above" in q_lower:
        info["has_or_higher"] = True
    if "or below" in q_lower or "or lower" in q_lower:
        info["has_or_lower"] = True
    part = q_lower.split("be ")[-1].split(" on ")[0] if "be " in q_lower else q_lower
    nums = [float(n) for n in re.findall(r'(\d+(?:\.\d+)?)', part)]
    if "between" in q_lower and len(nums) >= 2:
        info["low"], info["high"] = nums[0], nums[1]
        info["exact"] = (nums[0] + nums[1]) / 2
    elif nums:
        info["exact"] = nums[-1]
        if info["has_or_higher"]:
            info["low"] = nums[-1]
        elif info["has_or_lower"]:
            info["high"] = nums[-1]
    return info


def to_celsius(val, unit):
    if unit == "F" and val is not None:
        return round((val - 32) * 5 / 9, 1)
    return val


def would_resolve_yes(actual_c: float, info: dict) -> bool:
    """判断实际温度是否让这个市场 resolve YES"""
    if info["unit"] == "F":
        actual_f = actual_c * 9 / 5 + 32
    else:
        actual_f = None

    actual_in_unit = actual_f if info["unit"] == "F" else actual_c

    if info["has_or_higher"] and info["low"] is not None:
        return actual_in_unit >= info["low"]
    if info["has_or_lower"] and info["high"] is not None:
        return actual_in_unit <= info["high"]
    if info["low"] is not None and info["high"] is not None:
        return info["low"] <= actual_in_unit <= info["high"]
    if info["exact"] is not None:
        if info["unit"] == "F":
            return abs(actual_in_unit - info["exact"]) < 0.5
        else:
            return abs(actual_in_unit - info["exact"]) < 0.5
    return False


# ── 3. 策略模拟 ──
def simulate_strategy(markets: list, actuals: dict, predictions: dict,
                      min_price=0.10, max_price=0.75, min_volume=500,
                      min_edge=0.05, min_margin=1.2, daily_budget=3.0,
                      max_trades_day=3, strategy_name="default") -> dict:
    """模拟一个策略的表现"""
    trades = []
    daily_spent = defaultdict(float)

    # 按日期分组
    by_date_city = defaultdict(list)
    for m in markets:
        by_date_city[(m["date"], m["city"])].append(m)

    for (dt, city), city_markets in sorted(by_date_city.items()):
        actual = actuals.get((city, dt))
        pred = predictions.get((city, dt))
        if actual is None or pred is None:
            continue

        if daily_spent[dt] >= daily_budget:
            continue

        # 找候选交易
        candidates = []
        for m in city_markets:
            if m["yes_price"] is None:
                continue
            info = parse_question(m["question"])
            yes_p = m["yes_price"]
            no_p = m["no_price"] if m["no_price"] else 1 - yes_p
            vol = m.get("volume", 0)

            if vol < min_volume:
                continue

            temp_c = to_celsius(info["exact"], info["unit"])
            if temp_c is None:
                continue

            low_c = to_celsius(info.get("low"), info["unit"])
            high_c = to_celsius(info.get("high"), info["unit"])

            # 方向性市场: or higher
            if info["has_or_higher"]:
                threshold = to_celsius(info["low"], info["unit"]) or temp_c
                margin = pred - threshold
                if margin >= min_margin and min_price <= yes_p <= max_price:
                    edge = min(margin / 5.0, 0.4)
                    resolved_yes = would_resolve_yes(actual, info)
                    candidates.append({
                        "action": "BUY_YES", "price": yes_p, "edge": edge,
                        "resolved_yes": resolved_yes, "question": m["question"],
                        "type": "or_higher", "volume": vol,
                    })
                elif margin <= -2.5 and min_price <= no_p <= max_price:
                    edge = min(abs(margin) / 5.0, 0.3)
                    resolved_yes = would_resolve_yes(actual, info)
                    candidates.append({
                        "action": "BUY_NO", "price": no_p, "edge": edge,
                        "resolved_yes": resolved_yes, "question": m["question"],
                        "type": "or_higher_no", "volume": vol,
                    })

            # 方向性市场: or lower
            elif info["has_or_lower"]:
                threshold = to_celsius(info["high"], info["unit"]) or temp_c
                margin = threshold - pred
                if margin >= min_margin and min_price <= yes_p <= max_price:
                    edge = min(margin / 5.0, 0.4)
                    resolved_yes = would_resolve_yes(actual, info)
                    candidates.append({
                        "action": "BUY_YES", "price": yes_p, "edge": edge,
                        "resolved_yes": resolved_yes, "question": m["question"],
                        "type": "or_lower", "volume": vol,
                    })

            # 区间市场
            elif low_c is not None and high_c is not None and high_c - low_c >= 1.5:
                if low_c <= pred <= high_c and min_price <= yes_p <= max_price:
                    edge = 0.15
                    resolved_yes = would_resolve_yes(actual, info)
                    candidates.append({
                        "action": "BUY_YES", "price": yes_p, "edge": edge,
                        "resolved_yes": resolved_yes, "question": m["question"],
                        "type": "range", "volume": vol,
                    })

            # 精确温度: 只买 NO
            else:
                distance = abs(pred - temp_c)
                if distance >= 3.0 and yes_p >= 0.25 and min_price <= no_p <= max_price:
                    edge = min(distance / 8.0, 0.25)
                    resolved_yes = would_resolve_yes(actual, info)
                    candidates.append({
                        "action": "BUY_NO", "price": no_p, "edge": edge,
                        "resolved_yes": resolved_yes, "question": m["question"],
                        "type": "exact_no", "volume": vol,
                    })

        # 按 edge 排序，取最好的
        candidates.sort(key=lambda x: x["edge"], reverse=True)
        for c in candidates[:1]:  # 每城市最多1笔
            if c["edge"] < min_edge:
                continue
            if daily_spent[dt] >= daily_budget:
                break

            amount = min(1.0, daily_budget - daily_spent[dt])
            price = c["price"]
            shares = amount / price

            # 计算盈亏
            if c["action"] == "BUY_YES":
                pnl = (1.0 - price) * shares if c["resolved_yes"] else -amount
                win = c["resolved_yes"]
            else:  # BUY_NO
                pnl = (1.0 - price) * shares if not c["resolved_yes"] else -amount
                win = not c["resolved_yes"]

            trades.append({
                "date": dt, "city": city, "action": c["action"],
                "type": c["type"], "price": price, "amount": amount,
                "pnl": round(pnl, 2), "win": win, "edge": c["edge"],
                "question": c["question"][:80], "volume": c["volume"],
            })
            daily_spent[dt] += amount

    # 汇总
    total = len(trades)
    wins = sum(1 for t in trades if t["win"])
    total_pnl = sum(t["pnl"] for t in trades)
    total_invested = sum(t["amount"] for t in trades)
    win_rate = round(wins / total * 100, 1) if total else 0
    roi = round(total_pnl / total_invested * 100, 1) if total_invested else 0

    # 按类型分析
    by_type = defaultdict(lambda: {"count": 0, "wins": 0, "pnl": 0})
    for t in trades:
        by_type[t["type"]]["count"] += 1
        by_type[t["type"]]["wins"] += int(t["win"])
        by_type[t["type"]]["pnl"] += t["pnl"]

    # 按城市分析
    by_city = defaultdict(lambda: {"count": 0, "wins": 0, "pnl": 0})
    for t in trades:
        by_city[t["city"]]["count"] += 1
        by_city[t["city"]]["wins"] += int(t["win"])
        by_city[t["city"]]["pnl"] += t["pnl"]

    return {
        "strategy": strategy_name,
        "total_trades": total, "wins": wins, "losses": total - wins,
        "win_rate": win_rate, "total_pnl": round(total_pnl, 2),
        "total_invested": round(total_invested, 2), "roi": roi,
        "by_type": {k: {**v, "wr": round(v["wins"]/v["count"]*100,1) if v["count"] else 0, "pnl": round(v["pnl"],2)} for k, v in by_type.items()},
        "by_city": {k: {**v, "wr": round(v["wins"]/v["count"]*100,1) if v["count"] else 0, "pnl": round(v["pnl"],2)} for k, v in by_city.items()},
        "trades": trades,
    }


if __name__ == "__main__":
    print("=" * 60)
    print("交易策略回测")
    print("=" * 60)

    # 加载市场数据
    with open("backtest_markets.json") as f:
        markets = json.load(f)
    print(f"市场数据: {len(markets)} 条")

    # 获取实际温度
    dates = sorted(set(m["date"] for m in markets))
    start = date.fromisoformat(dates[0])
    end = date.fromisoformat(dates[-1])
    print(f"日期范围: {start} ~ {end}")
    print("获取实际温度...")
    actuals = fetch_actual_temps(start, end)
    print(f"实际温度: {len(actuals)} 条")

    # 获取模型预测
    from database import SessionLocal
    from models import Prediction
    db = SessionLocal()
    preds_db = db.query(Prediction).filter(
        Prediction.date >= start, Prediction.date <= end
    ).all()
    predictions = {(p.city, p.date.isoformat()): p.predicted_max_temp for p in preds_db}
    db.close()
    print(f"模型预测: {len(predictions)} 条")

    # ── 策略 A: 旧策略（买彩票） ──
    print("\n" + "─" * 50)
    old = simulate_strategy(markets, actuals, predictions,
        min_price=0.001, max_price=0.95, min_volume=0,
        min_edge=0.0, min_margin=0.5, strategy_name="旧策略(买彩票)")
    print(f"【{old['strategy']}】")
    print(f"  交易: {old['total_trades']} | 胜率: {old['win_rate']}% | PnL: ${old['total_pnl']} | ROI: {old['roi']}%")
    for t, v in old["by_type"].items():
        print(f"    {t}: {v['count']}笔 胜率{v['wr']}% PnL ${v['pnl']}")

    # ── 策略 B: 防亏版 ──
    print("\n" + "─" * 50)
    safe = simulate_strategy(markets, actuals, predictions,
        min_price=0.10, max_price=0.75, min_volume=1000,
        min_edge=0.05, min_margin=1.2, strategy_name="防亏版")
    print(f"【{safe['strategy']}】")
    print(f"  交易: {safe['total_trades']} | 胜率: {safe['win_rate']}% | PnL: ${safe['total_pnl']} | ROI: {safe['roi']}%")
    for t, v in safe["by_type"].items():
        print(f"    {t}: {v['count']}笔 胜率{v['wr']}% PnL ${v['pnl']}")

    # ── 策略 C: 激进方向版 ──
    print("\n" + "─" * 50)
    aggr = simulate_strategy(markets, actuals, predictions,
        min_price=0.15, max_price=0.65, min_volume=2000,
        min_edge=0.08, min_margin=2.0, strategy_name="高门槛方向版")
    print(f"【{aggr['strategy']}】")
    print(f"  交易: {aggr['total_trades']} | 胜率: {aggr['win_rate']}% | PnL: ${aggr['total_pnl']} | ROI: {aggr['roi']}%")
    for t, v in aggr["by_type"].items():
        print(f"    {t}: {v['count']}笔 胜率{v['wr']}% PnL ${v['pnl']}")

    # ── 策略 D: 只做 or_higher/or_lower ──
    print("\n" + "─" * 50)
    dir_only = simulate_strategy(markets, actuals, predictions,
        min_price=0.20, max_price=0.60, min_volume=1500,
        min_edge=0.06, min_margin=2.5, strategy_name="纯方向版")
    print(f"【{dir_only['strategy']}】")
    print(f"  交易: {dir_only['total_trades']} | 胜率: {dir_only['win_rate']}% | PnL: ${dir_only['total_pnl']} | ROI: {dir_only['roi']}%")
    for t, v in dir_only["by_type"].items():
        print(f"    {t}: {v['count']}笔 胜率{v['wr']}% PnL ${v['pnl']}")

    # 按城市对比最佳策略
    best = max([old, safe, aggr, dir_only], key=lambda s: s["roi"])
    print(f"\n{'=' * 50}")
    print(f"最佳策略: 【{best['strategy']}】 ROI={best['roi']}%")
    print(f"按城市:")
    for c, v in sorted(best["by_city"].items(), key=lambda x: x[1]["pnl"], reverse=True):
        print(f"  {c:12} | {v['count']}笔 | 胜率{v['wr']}% | PnL ${v['pnl']}")

    # 输出亏损交易详情
    losers = [t for t in best["trades"] if not t["win"]]
    if losers:
        print(f"\n亏损交易 ({len(losers)} 笔):")
        for t in losers:
            print(f"  {t['date']} {t['city']:10} | {t['action']} {t['type']:15} | 价{t['price']:.2f} | PnL ${t['pnl']}")
