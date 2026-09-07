"""
多策略交易引擎 — 5 大策略 + 动态权重路由

策略来源:
  S1 "Sharky确定性收割"  — 学自 Sharky6999 (98% 胜率, $31K 利润)
  S2 "Anon多市场分散"    — 学自 Anon 0x4e25 (79.6% 胜率, Sharpe 0.51)
  S3 "趋势一致"          — 我们回测验证 (ROI +217%, 胜率 70%)
  S4 "VVGogh事件驱动"    — 学自 VVGogh (83.5% 胜率, ROI 16.6%)
  S5 "Dropper大仓集中"   — 学自 Dropper (77.5% 胜率, $316K 利润, Sharpe 0.59)

路由逻辑:
  根据市场条件（价格、波动率、模型置信度、趋势方向）自动选择最优策略
"""

import math
import numpy as np
from dataclasses import dataclass, field
from typing import Optional


# ═══════════════════════════════════════════════════════════
# 数据结构
# ═══════════════════════════════════════════════════════════

@dataclass
class MarketContext:
    """单个市场的完整上下文"""
    city: str
    date: str
    question: str
    market_type: str          # exact / or_higher / or_lower / range
    threshold_c: float        # 阈值温度 °C
    yes_price: float          # YES 价格 (0~1)
    no_price: float           # NO 价格 (0~1)
    unit: str = "C"           # C / F
    exact_val: float = 0      # 原始单位的值

    # 模型数据
    model_temp: float = 0     # 模型预测温度 °C
    model_mae: float = 2.0    # 模型近期 MAE
    model_confidence: float = 50  # 模型置信度 (0-100)

    # 市场环境
    recent_temps: list = field(default_factory=list)  # 近 14 天实际温度
    city_volatility: float = 2.0   # 城市日间波动率
    trend_3d: float = 0       # 3 天趋势 (°C/天)
    trend_7d: float = 0       # 7 天趋势 (°C/天)
    consensus: float = 0      # 市场共识温度 (近期均值)
    std: float = 2.0          # 近期标准差


@dataclass
class TradeSignal:
    """策略输出的交易信号"""
    strategy: str             # 策略名称
    action: str               # BUY_YES / BUY_NO
    price: float              # 买入价
    edge: float               # 预期优势 (0~1)
    confidence: float         # 信心度 (0~100)
    size_multiplier: float = 1.0  # 仓位倍数 (相对基准)
    reason: str = ""          # 交易理由


# ═══════════════════════════════════════════════════════════
# 策略 S1: Sharky 确定性收割
# ═══════════════════════════════════════════════════════════
# 原理: 只买几乎确定会发生的事件 (YES价 > 0.85)
# 优点: 胜率极高 (~98%), 稳定
# 缺点: 单笔利润极低, 黑天鹅风险
# 适用: 模型高置信度 + 低波动城市 + 方向明确

def strategy_sharky(ctx: MarketContext) -> Optional[TradeSignal]:
    """
    确定性收割: 只在几乎确定的市场上赚小钱
    触发条件:
      - YES 价 >= 0.85 且模型方向一致 → BUY_YES
      - NO 价 >= 0.85 且模型方向一致 → BUY_NO
      - 模型 MAE < 2.0 (只在准确城市操作)
      - 城市波动率 < 3.0
    """
    if ctx.model_mae >= 2.0 or ctx.city_volatility >= 3.0:
        return None

    margin = _calc_margin(ctx)

    # 方向性市场: or_higher
    if ctx.market_type == "or_higher":
        if ctx.yes_price >= 0.85 and margin >= 3.0:
            edge = min(0.12, (ctx.yes_price - 0.80) * 0.5)
            return TradeSignal(
                strategy="S1_Sharky确定性收割", action="BUY_YES",
                price=ctx.yes_price, edge=edge,
                confidence=min(98, 85 + margin * 2),
                size_multiplier=0.8,
                reason=f"确定性收割: 模型{ctx.model_temp:.1f}°C >> 阈值{ctx.threshold_c:.1f}°C, YES价{ctx.yes_price:.0%}已很高"
            )
        if ctx.no_price >= 0.85 and margin <= -3.0:
            edge = min(0.12, (ctx.no_price - 0.80) * 0.5)
            return TradeSignal(
                strategy="S1_Sharky确定性收割", action="BUY_NO",
                price=ctx.no_price, edge=edge,
                confidence=min(98, 85 + abs(margin) * 2),
                size_multiplier=0.8,
                reason=f"确定性收割: 模型{ctx.model_temp:.1f}°C << 阈值{ctx.threshold_c:.1f}°C, NO价{ctx.no_price:.0%}已很高"
            )

    # or_lower
    if ctx.market_type == "or_lower":
        if ctx.yes_price >= 0.85 and margin <= -3.0:
            edge = min(0.12, (ctx.yes_price - 0.80) * 0.5)
            return TradeSignal(
                strategy="S1_Sharky确定性收割", action="BUY_YES",
                price=ctx.yes_price, edge=edge,
                confidence=min(98, 85 + abs(margin) * 2),
                size_multiplier=0.8,
                reason=f"确定性收割: 模型{ctx.model_temp:.1f}°C << 阈值{ctx.threshold_c:.1f}°C (or_lower), YES价{ctx.yes_price:.0%}"
            )

    # 精确温度: 买 NO (远离预测的精确温度几乎不可能命中)
    if ctx.market_type == "exact":
        distance = abs(ctx.model_temp - ctx.threshold_c)
        if ctx.no_price >= 0.85 and distance >= 4.0:
            edge = min(0.10, distance / 50)
            return TradeSignal(
                strategy="S1_Sharky确定性收割", action="BUY_NO",
                price=ctx.no_price, edge=edge,
                confidence=min(98, 88 + distance),
                size_multiplier=0.6,
                reason=f"确定性收割: 精确{ctx.threshold_c:.0f}°C 远离预测{ctx.model_temp:.1f}°C ({distance:.1f}°C), NO价{ctx.no_price:.0%}"
            )

    return None


# ═══════════════════════════════════════════════════════════
# 策略 S2: Anon 多市场分散
# ═══════════════════════════════════════════════════════════
# 原理: 在大量市场中找小优势, 每笔小仓位, 靠数量取胜
# 优点: 分散风险, Sharpe 高 (0.51), 适合自动化
# 缺点: 单笔利润小, 需要大量交易
# 适用: 所有市场类型, 只要有正 edge

def strategy_anon_diversified(ctx: MarketContext) -> Optional[TradeSignal]:
    """
    多市场分散: 任何有正 edge 的市场都做, 但仓位小
    触发条件:
      - 模型方向和市场定价有偏差 (edge > 0.02)
      - 价格在 0.10 ~ 0.70 (避免极端)
      - 不限市场类型
    """
    margin = _calc_margin(ctx)

    # 方向性市场
    if ctx.market_type in ("or_higher", "or_lower"):
        if margin > 0.5 and 0.10 <= ctx.yes_price <= 0.70:
            edge = min(0.25, margin / 8.0)
            if edge < 0.02:
                return None
            return TradeSignal(
                strategy="S2_Anon多市场分散", action="BUY_YES",
                price=ctx.yes_price, edge=edge,
                confidence=min(85, 50 + margin * 5),
                size_multiplier=0.5,  # 小仓位
                reason=f"分散策略: margin={margin:+.1f}°C, edge={edge:.3f}, YES价{ctx.yes_price:.0%}"
            )
        if margin < -0.5 and 0.10 <= ctx.no_price <= 0.70:
            edge = min(0.25, abs(margin) / 8.0)
            if edge < 0.02:
                return None
            return TradeSignal(
                strategy="S2_Anon多市场分散", action="BUY_NO",
                price=ctx.no_price, edge=edge,
                confidence=min(85, 50 + abs(margin) * 5),
                size_multiplier=0.5,
                reason=f"分散策略: margin={margin:+.1f}°C, edge={edge:.3f}, NO价{ctx.no_price:.0%}"
            )

    # 精确温度: 只买 NO (远离的)
    if ctx.market_type == "exact":
        distance = abs(ctx.model_temp - ctx.threshold_c)
        if distance >= 2.0 and 0.10 <= ctx.no_price <= 0.70:
            edge = min(0.20, distance / 12.0)
            if edge < 0.02:
                return None
            return TradeSignal(
                strategy="S2_Anon多市场分散", action="BUY_NO",
                price=ctx.no_price, edge=edge,
                confidence=min(80, 45 + distance * 5),
                size_multiplier=0.4,
                reason=f"分散策略: 精确{ctx.threshold_c:.0f}°C 偏离{distance:.1f}°C, NO价{ctx.no_price:.0%}"
            )

    return None


# ═══════════════════════════════════════════════════════════
# 策略 S3: 趋势一致 (我们的回测验证策略)
# ═══════════════════════════════════════════════════════════
# 原理: 只在模型预测方向和近期趋势一致时交易
# 优点: 回测 ROI +217%, 胜率 70%, 经过实证验证
# 缺点: 交易机会较少, 需要明确趋势
# 适用: 有明确趋势的城市 + 方向性市场

def strategy_trend_aligned(ctx: MarketContext) -> Optional[TradeSignal]:
    """
    趋势一致: 模型方向 + 近期趋势方向必须一致
    触发条件:
      - 模型预测偏离均值 > 0.5σ
      - 3 天趋势方向和预测方向一致
      - 价格在 0.15 ~ 0.55
      - 只做方向性市场 (or_higher / or_lower)
    """
    if ctx.market_type not in ("or_higher", "or_lower"):
        return None

    margin = _calc_margin(ctx)
    z_score = (ctx.model_temp - ctx.consensus) / max(ctx.std, 1.0)
    pred_dir = 1 if ctx.model_temp > ctx.consensus else -1
    trend_dir = 1 if ctx.trend_3d > 0.2 else (-1 if ctx.trend_3d < -0.2 else 0)

    # 方向必须一致
    if pred_dir != trend_dir or trend_dir == 0:
        return None

    if abs(z_score) < 0.5:
        return None

    if margin > 1.0 and 0.15 <= ctx.yes_price <= 0.55:
        edge = min(0.35, margin / 5.0)
        return TradeSignal(
            strategy="S3_趋势一致", action="BUY_YES",
            price=ctx.yes_price, edge=edge,
            confidence=min(90, 55 + margin * 6 + abs(z_score) * 5),
            size_multiplier=1.0,
            reason=f"趋势一致: z={z_score:+.1f}, trend={ctx.trend_3d:+.1f}°C/d, margin={margin:+.1f}°C"
        )

    if margin < -1.0 and 0.15 <= ctx.no_price <= 0.55:
        edge = min(0.35, abs(margin) / 5.0)
        return TradeSignal(
            strategy="S3_趋势一致", action="BUY_NO",
            price=ctx.no_price, edge=edge,
            confidence=min(90, 55 + abs(margin) * 6 + abs(z_score) * 5),
            size_multiplier=1.0,
            reason=f"趋势一致: z={z_score:+.1f}, trend={ctx.trend_3d:+.1f}°C/d, margin={margin:+.1f}°C"
        )

    return None


# ═══════════════════════════════════════════════════════════
# 策略 S4: VVGogh 事件驱动
# ═══════════════════════════════════════════════════════════
# 原理: 只在定价明显偏差时出手, 宁可少交易也不做没把握的
# 优点: ROI 最高 (16.6%), 胜率 83.5%
# 缺点: 交易频率低, 需要等待机会
# 适用: 模型 MAE 低 + 市场定价偏差大 + 高置信度

def strategy_vvgogh_event(ctx: MarketContext) -> Optional[TradeSignal]:
    """
    事件驱动: 只在市场定价明显错误时出手
    触发条件:
      - 模型 MAE < 1.5 (只在最准的城市)
      - margin >= 2.5°C (定价偏差大)
      - 模型置信度 >= 70
      - 价格在 0.20 ~ 0.60
    """
    if ctx.model_mae >= 1.5 or ctx.model_confidence < 70:
        return None

    margin = _calc_margin(ctx)

    if ctx.market_type in ("or_higher", "or_lower"):
        if abs(margin) >= 2.5 and 0.20 <= (ctx.yes_price if margin > 0 else ctx.no_price) <= 0.60:
            price = ctx.yes_price if margin > 0 else ctx.no_price
            action = "BUY_YES" if margin > 0 else "BUY_NO"
            edge = min(0.40, abs(margin) / 5.0)
            return TradeSignal(
                strategy="S4_VVGogh事件驱动", action=action,
                price=price, edge=edge,
                confidence=min(95, 70 + abs(margin) * 4),
                size_multiplier=1.5,  # 高确信 → 大仓位
                reason=f"事件驱动: MAE={ctx.model_mae:.1f}°C, margin={margin:+.1f}°C, 定价偏差明显"
            )

    # 精确温度: 模型非常准时, 买最接近预测的 YES
    if ctx.market_type == "exact":
        distance = abs(ctx.model_temp - ctx.threshold_c)
        if distance <= ctx.model_mae * 0.8 and 0.20 <= ctx.yes_price <= 0.50:
            edge = min(0.30, (1 - distance / ctx.model_mae) * 0.3)
            if edge < 0.05:
                return None
            return TradeSignal(
                strategy="S4_VVGogh事件驱动", action="BUY_YES",
                price=ctx.yes_price, edge=edge,
                confidence=min(85, 65 + (1 - distance / ctx.model_mae) * 20),
                size_multiplier=1.2,
                reason=f"事件驱动: 精确{ctx.threshold_c:.0f}°C ≈ 预测{ctx.model_temp:.1f}°C (误差{distance:.1f}°C < MAE{ctx.model_mae:.1f}°C)"
            )

    return None


# ═══════════════════════════════════════════════════════════
# 策略 S5: Dropper 大仓集中
# ═══════════════════════════════════════════════════════════
# 原理: 少量高确信交易, 每笔大仓位, Sharpe 最高 (0.59)
# 优点: 资金效率高, 风险调整收益好
# 缺点: 单笔风险大, 需要极高确信度
# 适用: 多重信号共振 (模型+趋势+波动率+MAE 全部对齐)

def strategy_dropper_concentrated(ctx: MarketContext) -> Optional[TradeSignal]:
    """
    大仓集中: 只在所有信号共振时出手, 但仓位大
    触发条件 (全部满足):
      - 模型 MAE < 1.5
      - 城市波动率 < 2.5
      - margin >= 3.0°C
      - 趋势方向一致
      - 模型置信度 >= 75
      - 价格在 0.25 ~ 0.55
    """
    if ctx.model_mae >= 1.5 or ctx.city_volatility >= 2.5 or ctx.model_confidence < 75:
        return None

    margin = _calc_margin(ctx)
    pred_dir = 1 if ctx.model_temp > ctx.consensus else -1
    trend_dir = 1 if ctx.trend_3d > 0.3 else (-1 if ctx.trend_3d < -0.3 else 0)

    if pred_dir != trend_dir or trend_dir == 0:
        return None

    if ctx.market_type not in ("or_higher", "or_lower"):
        return None

    if abs(margin) < 3.0:
        return None

    price = ctx.yes_price if margin > 0 else ctx.no_price
    action = "BUY_YES" if margin > 0 else "BUY_NO"

    if not (0.25 <= price <= 0.55):
        return None

    edge = min(0.45, abs(margin) / 4.5)
    return TradeSignal(
        strategy="S5_Dropper大仓集中", action=action,
        price=price, edge=edge,
        confidence=min(95, 75 + abs(margin) * 3),
        size_multiplier=2.5,  # 大仓位
        reason=f"大仓集中: MAE={ctx.model_mae:.1f}, vol={ctx.city_volatility:.1f}, margin={margin:+.1f}°C, trend={ctx.trend_3d:+.1f}, 全信号共振"
    )


# ═══════════════════════════════════════════════════════════
# 动态路由器: 根据市场条件选择最优策略
# ═══════════════════════════════════════════════════════════

# 策略优先级 (从高到低):
#   S5 Dropper  — 全信号共振时最优, 但机会最少
#   S4 VVGogh   — 定价偏差大时次优
#   S3 趋势一致 — 有趋势时的默认策略
#   S1 Sharky   — 高价确定性市场的兜底
#   S2 Anon     — 所有其他情况的兜底

ALL_STRATEGIES = [
    ("S5_Dropper大仓集中",   strategy_dropper_concentrated),
    ("S4_VVGogh事件驱动",    strategy_vvgogh_event),
    ("S3_趋势一致",          strategy_trend_aligned),
    ("S1_Sharky确定性收割",  strategy_sharky),
    ("S2_Anon多市场分散",    strategy_anon_diversified),
]


def route_strategy(ctx: MarketContext) -> Optional[TradeSignal]:
    """
    动态路由: 按优先级尝试每个策略, 返回第一个触发的信号

    路由逻辑:
    ┌─────────────────────────────────────────────────────────┐
    │ 条件                          │ 策略              │ 仓位 │
    ├─────────────────────────────────────────────────────────┤
    │ MAE<1.5 + vol<2.5 + margin≥3  │ S5 Dropper 大仓   │ 2.5x │
    │   + trend一致 + conf≥75       │                    │      │
    ├─────────────────────────────────────────────────────────┤
    │ MAE<1.5 + margin≥2.5          │ S4 VVGogh 事件     │ 1.5x │
    │   + conf≥70                   │                    │      │
    ├─────────────────────────────────────────────────────────┤
    │ z>0.5 + trend一致             │ S3 趋势一致        │ 1.0x │
    │   + 方向性市场                │                    │      │
    ├─────────────────────────────────────────────────────────┤
    │ YES/NO价≥0.85 + MAE<2.0       │ S1 Sharky 确定性   │ 0.8x │
    │   + vol<3.0                   │                    │      │
    ├─────────────────────────────────────────────────────────┤
    │ edge>0.02 + 价格0.10~0.70     │ S2 Anon 分散       │ 0.5x │
    │   (兜底策略)                  │                    │      │
    └─────────────────────────────────────────────────────────┘
    """
    for name, strategy_fn in ALL_STRATEGIES:
        signal = strategy_fn(ctx)
        if signal is not None:
            return signal
    return None


def route_all_strategies(ctx: MarketContext) -> list[TradeSignal]:
    """返回所有触发的策略信号 (用于模拟盘对比)"""
    signals = []
    for name, strategy_fn in ALL_STRATEGIES:
        signal = strategy_fn(ctx)
        if signal is not None:
            signals.append(signal)
    return signals


# ═══════════════════════════════════════════════════════════
# 辅助函数
# ═══════════════════════════════════════════════════════════

def _calc_margin(ctx: MarketContext) -> float:
    """计算模型预测和市场阈值的温差 (正=模型认为更高)"""
    if ctx.market_type == "or_higher":
        return ctx.model_temp - ctx.threshold_c
    elif ctx.market_type == "or_lower":
        return ctx.threshold_c - ctx.model_temp
    elif ctx.market_type == "exact":
        return ctx.model_temp - ctx.threshold_c
    return 0


def compute_market_context(city: str, dt: str, market: dict,
                           model_temp: float, model_mae: float,
                           recent_temps: list) -> MarketContext:
    """从原始数据构建完整的市场上下文"""
    temps = recent_temps or []
    consensus = float(np.mean(temps[-7:])) if len(temps) >= 3 else model_temp
    std = max(1.0, float(np.std(temps[-7:]))) if len(temps) >= 3 else 2.0
    trend_3d = (temps[-1] - temps[-3]) / 2 if len(temps) >= 3 else 0
    trend_7d = (temps[-1] - temps[-7]) / 6 if len(temps) >= 7 else trend_3d
    vol = float(np.mean([abs(temps[i] - temps[i-1]) for i in range(1, len(temps))])) if len(temps) >= 3 else 2.0

    # 模型置信度: 基于 MAE 和波动率
    conf = max(20, min(95, 80 - model_mae * 15 + (3 - vol) * 5))

    return MarketContext(
        city=city, date=dt,
        question=market["question"],
        market_type=market["type"],
        threshold_c=market["threshold_c"],
        yes_price=market["yes_price"],
        no_price=market["no_price"],
        unit=market.get("unit", "C"),
        exact_val=market.get("exact_val", market["threshold_c"]),
        model_temp=model_temp,
        model_mae=model_mae,
        model_confidence=conf,
        recent_temps=temps,
        city_volatility=vol,
        trend_3d=trend_3d,
        trend_7d=trend_7d,
        consensus=consensus,
        std=std,
    )
