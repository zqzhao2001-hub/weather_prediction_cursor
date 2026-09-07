"""
Polymarket 自动交易引擎
- 从项目根目录 私钥.env 读取凭证（运行时加载，密钥仅存内存）
- 通过 slug 直接定位天气市场 → 匹配温度选项 → 下单 → 记录
"""

import os
import re
import json
import time
import logging
import requests
from datetime import date, datetime, timedelta
from dotenv import load_dotenv
from eth_account import Account

logger = logging.getLogger("trader")

ENV_PATH = os.path.join(os.path.dirname(__file__), "..", "私钥.env")
load_dotenv(ENV_PATH)

GAMMA_API = "https://gamma-api.polymarket.com"
CLOB_HOST = "https://clob.polymarket.com"
CHAIN_ID = 137

DAILY_BUDGET_BASE = 1.0
MAX_SINGLE_TRADE_USD = 0.5
MIN_CONFIDENCE = 55
MIN_SPREAD_C = 1.8
MAX_TRADES_PER_DAY = 3

# 风控参数（回测验证 S3 策略）
MIN_PRICE = 0.15
MAX_PRICE = 0.55
MIN_EDGE = 0.03
# Toronto 回测唯一亏损城市，排除
BLACKLIST_CITIES = {"toronto"}

CITY_PM_SLUG = {
    "seoul": "seoul",
    "nyc": "new-york-city",
    "london": "london",
    "miami": "miami",
    "seattle": "seattle",
    "ankara": "ankara",
    "tokyo": "tokyo",
    "toronto": "toronto",
    "paris": "paris",
    "hongkong": "hong-kong",
    "shanghai": "shanghai",
}

MONTH_NAMES = {
    1: "january", 2: "february", 3: "march", 4: "april",
    5: "may", 6: "june", 7: "july", 8: "august",
    9: "september", 10: "october", 11: "november", 12: "december",
}


def _c_to_f(c):
    return round(c * 9 / 5 + 32, 1)


def _parse_temp_from_question(question: str) -> dict:
    """从市场问题中提取温度信息"""
    q = question.lower()
    info = {"unit": "C", "low": None, "high": None, "exact": None, "has_or_higher": False, "has_or_lower": False}

    if "°f" in q or "°f" in question:
        info["unit"] = "F"

    if "or higher" in q or "or above" in q:
        info["has_or_higher"] = True
    if "or below" in q or "or lower" in q:
        info["has_or_lower"] = True

    nums = re.findall(r'(\d+(?:\.\d+)?)', q.split("be ")[-1].split(" on ")[0] if "be " in q else q)
    nums = [float(n) for n in nums]

    if "between" in q and len(nums) >= 2:
        info["low"] = nums[0]
        info["high"] = nums[1]
        info["exact"] = (nums[0] + nums[1]) / 2
    elif len(nums) == 2 and "-" in q.split("be ")[-1]:
        info["low"] = nums[0]
        info["high"] = nums[1]
        info["exact"] = (nums[0] + nums[1]) / 2
    elif len(nums) >= 1:
        info["exact"] = nums[0]
        if info["has_or_higher"]:
            info["low"] = nums[0]
            info["high"] = nums[0] + 100
        elif info["has_or_lower"]:
            info["low"] = nums[0] - 100
            info["high"] = nums[0]
        else:
            info["low"] = nums[0]
            info["high"] = nums[0]

    return info


class PolymarketTrader:
    def __init__(self):
        self.client = None
        self.initialized = False
        self.error = None
        self.wallet_address = None
        self._init_client()

    def _init_client(self):
        pk = os.getenv("POLYNOMIAL_KEY")
        if not pk:
            self.error = "POLYNOMIAL_KEY 未在 私钥.env 中配置"
            return
        try:
            acct = Account.from_key(pk)
            self.wallet_address = acct.address
        except Exception as e:
            self.error = f"私钥格式无效: {e}"
            return

        proxy_addr = os.getenv("POLYMARKET_PROXY_ADDRESS", "").strip()
        if not proxy_addr:
            self.error = "POLYMARKET_PROXY_ADDRESS 未配置（Polymarket 个人主页地址）"
            return

        try:
            from py_clob_client.client import ClobClient
            self.client = ClobClient(
                CLOB_HOST,
                key=pk,
                chain_id=CHAIN_ID,
                signature_type=1,
                funder=proxy_addr,
            )
            self.client.set_api_creds(
                self.client.create_or_derive_api_creds()
            )
            self.initialized = True
            self.proxy_address = proxy_addr
            logger.info(f"交易客户端初始化成功, EOA: {self.wallet_address}, 代理: {proxy_addr}")
        except Exception as e:
            self.error = f"CLOB 客户端初始化失败: {e}"
            logger.error(self.error)

    def get_status(self, daily_budget: float = None) -> dict:
        budget = daily_budget if daily_budget is not None else DAILY_BUDGET_BASE
        status = {
            "initialized": self.initialized,
            "wallet_address": self.wallet_address,
            "error": self.error,
            "daily_budget": round(budget, 2),
            "daily_budget_base": DAILY_BUDGET_BASE,
            "max_single_trade": MAX_SINGLE_TRADE_USD,
            "strategy": "S3_trend_aligned",
            "strategy_name": "趋势一致-回测验证版",
            "min_confidence": MIN_CONFIDENCE,
            "min_spread": MIN_SPREAD_C,
            "max_trades_per_day": MAX_TRADES_PER_DAY,
            "price_band": [MIN_PRICE, MAX_PRICE],
            "blacklist": list(BLACKLIST_CITIES),
        }
        if self.initialized:
            try:
                from py_clob_client.clob_types import BalanceAllowanceParams, AssetType
                bal = self.client.get_balance_allowance(
                    BalanceAllowanceParams(asset_type=AssetType.COLLATERAL)
                )
                raw = int(bal.get("balance", "0"))
                status["usdc_balance"] = round(raw / 1e6, 2)
            except Exception as e:
                status["usdc_balance"] = None
                status["balance_error"] = str(e)
        return status

    # ── 市场定位 ────────────────────────────────

    def _build_event_slug(self, city_id: str, target_date: date) -> str:
        """构造 Polymarket 天气事件 slug"""
        pm_city = CITY_PM_SLUG.get(city_id)
        if not pm_city:
            return ""
        month = MONTH_NAMES[target_date.month]
        return f"highest-temperature-in-{pm_city}-on-{month}-{target_date.day}-{target_date.year}"

    def fetch_weather_event(self, city_id: str, target_date: date) -> dict | None:
        """通过 slug 直接获取天气事件及其所有子市场"""
        slug = self._build_event_slug(city_id, target_date)
        if not slug:
            return None
        try:
            resp = requests.get(
                f"{GAMMA_API}/events",
                params={"slug": slug},
                timeout=15,
            )
            if resp.status_code != 200:
                return None
            events = resp.json()
            if events:
                return events[0]
        except Exception as e:
            logger.warning(f"获取事件失败 ({slug}): {e}")
        return None

    def parse_event_markets(self, event: dict, pred_temp_c: float) -> list[dict]:
        """解析事件中的所有温度子市场，并计算与预测的匹配度"""
        markets = event.get("markets", [])
        parsed = []
        for m in markets:
            question = m.get("question", "")
            info = _parse_temp_from_question(question)

            tokens_raw = m.get("clobTokenIds", [])
            if isinstance(tokens_raw, str):
                try:
                    tokens = json.loads(tokens_raw)
                except (json.JSONDecodeError, TypeError):
                    tokens = []
            else:
                tokens = tokens_raw or []

            prices_raw = m.get("outcomePrices", '["0.5", "0.5"]')
            if isinstance(prices_raw, str):
                try:
                    prices_list = json.loads(prices_raw)
                    prices = [float(p) for p in prices_list]
                except (json.JSONDecodeError, ValueError, TypeError):
                    prices = [0.5, 0.5]
            elif isinstance(prices_raw, list):
                try:
                    prices = [float(p) for p in prices_raw]
                except (ValueError, TypeError):
                    prices = [0.5, 0.5]
            else:
                prices = [0.5, 0.5]

            if len(tokens) < 2:
                continue

            temp_c = info["exact"]
            if info["unit"] == "F" and temp_c is not None:
                temp_c = round((temp_c - 32) * 5 / 9, 1)
                if info["low"] is not None:
                    info["low_c"] = round((info["low"] - 32) * 5 / 9, 1)
                if info["high"] is not None:
                    info["high_c"] = round((info["high"] - 32) * 5 / 9, 1)
            else:
                info["low_c"] = info.get("low")
                info["high_c"] = info.get("high")

            distance = abs(pred_temp_c - temp_c) if temp_c is not None else 999

            parsed.append({
                "market_id": m.get("id"),
                "condition_id": m.get("conditionId"),
                "question": question,
                "yes_token": tokens[0],
                "no_token": tokens[1],
                "yes_price": prices[0],
                "no_price": prices[1] if len(prices) > 1 else 1 - prices[0],
                "neg_risk": m.get("negRisk", True),
                "temp_info": info,
                "temp_c": temp_c,
                "distance": distance,
                "has_or_higher": info["has_or_higher"],
                "has_or_lower": info["has_or_lower"],
                "volume": float(m.get("volumeNum") or 0),
            })

        parsed.sort(key=lambda x: x["distance"])
        return parsed

    def determine_best_trade(self, parsed_markets: list[dict], pred_temp_c: float, confidence: float) -> dict | None:
        """
        S3「趋势一致」策略（回测 ROI +217%, 胜率 70%）

        核心规则：
        1. 只做 or-higher / or-lower 方向性市场
        2. 价格带 0.15 ~ 0.55（不买彩票，不追高价）
        3. 预测方向需和近期趋势一致（由调用方保证）
        4. 排除黑名单城市
        5. 精确温度市场只允许买 NO（且要求大幅偏离）
        """
        if not parsed_markets:
            return None

        candidates = []

        for m in parsed_markets:
            yes_price = m["yes_price"]
            no_price = m["no_price"]
            temp_c = m["temp_c"]
            if temp_c is None:
                continue

            low_c = m["temp_info"].get("low_c") or m["temp_info"].get("low")
            high_c = m["temp_info"].get("high_c") or m["temp_info"].get("high")
            if m["temp_info"]["unit"] == "F":
                if low_c is None and m["temp_info"].get("low") is not None:
                    low_c = round((m["temp_info"]["low"] - 32) * 5 / 9, 1)
                if high_c is None and m["temp_info"].get("high") is not None:
                    high_c = round((m["temp_info"]["high"] - 32) * 5 / 9, 1)

            # ── 方向性市场: or higher ──
            if m["has_or_higher"]:
                threshold_c = low_c if low_c is not None else temp_c
                margin = pred_temp_c - threshold_c
                if margin >= 1.0 and MIN_PRICE <= yes_price <= MAX_PRICE:
                    edge = min(margin / 5.0, 0.4)
                    ev = edge * (confidence / 100)
                    candidates.append({
                        **m, "action": "BUY_YES",
                        "token_id": m["yes_token"],
                        "price": yes_price, "ev": ev,
                        "reason": f"预测 {pred_temp_c}°C > 阈值 {threshold_c}°C (+{margin:.1f}°C), YES价 {yes_price:.0%}",
                    })
                elif margin <= -2.0 and MIN_PRICE <= no_price <= MAX_PRICE:
                    edge = min(abs(margin) / 5.0, 0.3)
                    ev = edge * (confidence / 100) * 0.7
                    candidates.append({
                        **m, "action": "BUY_NO",
                        "token_id": m["no_token"],
                        "price": no_price, "ev": ev,
                        "reason": f"预测 {pred_temp_c}°C < 阈值 {threshold_c}°C ({margin:.1f}°C), 买 NO {no_price:.0%}",
                    })

            # ── 方向性市场: or lower ──
            elif m["has_or_lower"]:
                threshold_c = high_c if high_c is not None else temp_c
                margin = threshold_c - pred_temp_c
                if margin >= 1.0 and MIN_PRICE <= yes_price <= MAX_PRICE:
                    edge = min(margin / 5.0, 0.4)
                    ev = edge * (confidence / 100)
                    candidates.append({
                        **m, "action": "BUY_YES",
                        "token_id": m["yes_token"],
                        "price": yes_price, "ev": ev,
                        "reason": f"预测 {pred_temp_c}°C < 阈值 {threshold_c}°C (+{margin:.1f}°C margin), YES价 {yes_price:.0%}",
                    })

            # ── 区间市场 ──
            else:
                is_range = (low_c is not None and high_c is not None and high_c - low_c >= 1.5)
                if is_range and low_c <= pred_temp_c <= high_c and MIN_PRICE <= yes_price <= MAX_PRICE:
                    edge = 0.15
                    ev = edge * (confidence / 100)
                    candidates.append({
                        **m, "action": "BUY_YES",
                        "token_id": m["yes_token"],
                        "price": yes_price, "ev": ev,
                        "reason": f"预测 {pred_temp_c}°C 在区间 [{low_c}-{high_c}]°C 内, YES价 {yes_price:.0%}",
                    })

                # 精确温度: 只买 NO（防彩票）
                if not is_range and m["distance"] >= 3.0 and yes_price >= 0.25 and MIN_PRICE <= no_price <= MAX_PRICE:
                    edge = min(m["distance"] / 8.0, 0.25)
                    ev = edge * (confidence / 100) * 0.55
                    candidates.append({
                        **m, "action": "BUY_NO",
                        "token_id": m["no_token"],
                        "price": no_price, "ev": ev,
                        "reason": f"预测 {pred_temp_c}°C 远离 {temp_c}°C ({m['distance']:.1f}°C), 买 NO {no_price:.0%}",
                    })

        if not candidates:
            return None

        candidates.sort(key=lambda x: x["ev"], reverse=True)
        best = candidates[0]
        if best["ev"] < MIN_EDGE:
            return None
        return best

    # ── 下单 ────────────────────────────────

    def execute_order(self, token_id: str, price: float, amount_usd: float, neg_risk: bool = True) -> dict:
        if not self.initialized:
            return {"success": False, "error": self.error}

        amount_usd = max(amount_usd, 1.0)

        try:
            tick_size_str = self.client.get_tick_size(token_id=token_id)
        except Exception:
            tick_size_str = "0.01"
        tick = float(tick_size_str)
        price = round(round(price / tick) * tick, 4)
        price = max(tick, min(price, 1.0 - tick))

        size = round(amount_usd / price, 2)
        if size < 1:
            size = 1.0

        try:
            from py_clob_client.clob_types import OrderArgs, OrderType
            from py_clob_client.order_builder.constants import BUY

            resp = self.client.create_and_post_order(
                OrderArgs(
                    token_id=token_id,
                    price=price,
                    size=size,
                    side=BUY,
                ),
            )
            order_id = resp.get("orderID", "")
            status = resp.get("status", "unknown")
            err = resp.get("errorMsg", "")
            if err:
                return {"success": False, "error": err, "order_id": order_id, "status": status}
            logger.info(f"下单成功: {order_id} | {status} | {size} @ ${price}")
            return {
                "success": True,
                "order_id": order_id,
                "status": status,
                "price": price,
                "size": size,
                "amount_usd": round(price * size, 2),
            }
        except Exception as e:
            logger.error(f"下单失败: {e}")
            return {"success": False, "error": str(e)}

    # ── 高层交易流程 ────────────────────────────

    def execute_signal(self, signal: dict) -> dict:
        """完整执行一个交易信号: 搜索市场 → 匹配选项 → 下单"""
        result = {
            "city": signal["city"],
            "date": signal["date"],
            "signal_type": signal["signal_type"],
            "direction": signal.get("direction"),
            "confidence": signal["confidence"],
            "market_found": False,
            "trade_placed": False,
        }

        if signal["signal_type"] == "HOLD":
            result["skip_reason"] = "HOLD 信号，跳过"
            return result
        if signal["confidence"] < MIN_CONFIDENCE:
            result["skip_reason"] = f"信心度 {signal['confidence']}% < {MIN_CONFIDENCE}% 阈值"
            return result
        if abs(signal.get("spread", 0)) < MIN_SPREAD_C:
            result["skip_reason"] = f"价差 {signal.get('spread', 0)}°C < {MIN_SPREAD_C}°C 阈值"
            return result

        target_date = date.fromisoformat(signal["date"])
        event = self.fetch_weather_event(signal["city"], target_date)
        if not event:
            result["skip_reason"] = f"未找到 Polymarket 天气市场 (slug: {self._build_event_slug(signal['city'], target_date)})"
            return result

        result["market_found"] = True
        result["event_id"] = event.get("id")
        result["event_title"] = event.get("title")

        pred_temp = signal["model_temp"]
        parsed = self.parse_event_markets(event, pred_temp)
        if not parsed:
            result["skip_reason"] = "无法解析市场温度选项"
            return result

        result["available_options"] = len(parsed)
        result["closest_option"] = f"{parsed[0]['temp_c']}°C (距预测 {parsed[0]['distance']:.1f}°C)"

        trade = self.determine_best_trade(parsed, pred_temp, signal["confidence"])
        if not trade:
            result["skip_reason"] = "无可盈利交易（价格已充分反映或无匹配）"
            return result

        result["trade_info"] = {
            "action": trade["action"],
            "token_id": trade["token_id"][:20] + "...",
            "price": trade["price"],
            "temp_c": trade["temp_c"],
            "question": trade["question"][:80],
            "reason": trade["reason"],
            "ev": round(trade["ev"], 3),
        }

        if signal.get("_amount_hint"):
            amount = signal["_amount_hint"]
        else:
            conf_ratio = min(signal["confidence"] / 100, 1.0)
            amount = round(min(MAX_SINGLE_TRADE_USD * conf_ratio, MAX_SINGLE_TRADE_USD), 2)
            amount = max(0.5, amount)

        order = self.execute_order(
            trade["token_id"], trade["price"],
            amount, neg_risk=trade.get("neg_risk", True),
        )
        result["order_result"] = order
        result["trade_placed"] = order.get("success", False)
        result["market_id"] = trade.get("market_id")
        result["market_question"] = trade.get("question")
        return result

    def auto_trade_cycle(self, signals: list[dict], daily_budget: float = DAILY_BUDGET_BASE, spent_today: float = 0) -> list[dict]:
        """S3「趋势一致」策略：回测 ROI +217%, 胜率 70%"""
        if not self.initialized:
            return [{"error": self.error}]

        actionable = [
            s for s in signals
            if s["signal_type"] != "HOLD"
            and s["confidence"] >= MIN_CONFIDENCE
            and abs(s.get("spread", 0)) >= MIN_SPREAD_C
            and s.get("city", "") not in BLACKLIST_CITIES
        ]
        actionable.sort(key=lambda s: s["confidence"], reverse=True)
        actionable = actionable[:MAX_TRADES_PER_DAY]

        budget_left = daily_budget - spent_today
        results = []

        if not actionable:
            return results

        total_conf = sum(s["confidence"] for s in actionable)

        for sig in actionable:
            if budget_left <= 0.8:
                results.append({
                    "city": sig["city"], "direction": sig.get("direction"),
                    "skip_reason": f"日预算已用完 (剩 ${budget_left:.2f})",
                    "trade_placed": False, "confidence": sig["confidence"],
                })
                continue

            conf_weight = sig["confidence"] / total_conf
            amount = round(max(1.0, min(budget_left, daily_budget * conf_weight)), 2)
            amount = min(amount, MAX_SINGLE_TRADE_USD, budget_left)

            sig["_amount_hint"] = amount
            r = self.execute_signal(sig)
            results.append(r)

            if r.get("trade_placed"):
                used = r.get("order_result", {}).get("amount_usd", 0)
                budget_left -= used

            time.sleep(0.3)

        return results

    def search_weather_markets(self, city_id: str, target_date: date) -> list[dict]:
        """搜索并返回格式化的市场信息"""
        event = self.fetch_weather_event(city_id, target_date)
        if not event:
            return []
        markets = event.get("markets", [])
        result = []
        for m in markets:
            info = _parse_temp_from_question(m.get("question", ""))
            prices_raw = m.get("outcomePrices", "[]")
            if isinstance(prices_raw, str):
                try:
                    prices = [float(p) for p in json.loads(prices_raw)]
                except (json.JSONDecodeError, ValueError, TypeError):
                    prices = []
            elif isinstance(prices_raw, list):
                try:
                    prices = [float(p) for p in prices_raw]
                except (ValueError, TypeError):
                    prices = []
            else:
                prices = []
            result.append({
                "id": m.get("id"),
                "question": m.get("question"),
                "outcomes": m.get("outcomes"),
                "yes_price": prices[0] if prices else None,
                "no_price": prices[1] if len(prices) > 1 else None,
                "neg_risk": m.get("negRisk"),
                "temp_info": info,
                "best_bid": m.get("bestBid"),
                "best_ask": m.get("bestAsk"),
                "volume": m.get("volumeNum"),
            })
        return result

    def find_best_market(self, city_id: str, target_date: date) -> dict | None:
        """向后兼容接口"""
        event = self.fetch_weather_event(city_id, target_date)
        if event:
            return {"id": event.get("id"), "title": event.get("title"), "markets": event.get("markets", [])}
        return None

    def get_positions(self) -> list[dict]:
        if not self.initialized:
            return []
        try:
            positions = self.client.get_positions()
            return positions if isinstance(positions, list) else []
        except Exception as e:
            logger.error(f"获取持仓失败: {e}")
            return []

    def cancel_all(self) -> dict:
        if not self.initialized:
            return {"success": False, "error": self.error}
        try:
            resp = self.client.cancel_all()
            return {"success": True, "response": resp}
        except Exception as e:
            return {"success": False, "error": str(e)}


_trader_instance = None


def get_trader() -> PolymarketTrader:
    global _trader_instance
    if _trader_instance is None:
        _trader_instance = PolymarketTrader()
    return _trader_instance
