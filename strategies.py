"""Core scoring helpers. Paper-trading / research only; no live orders."""
from __future__ import annotations

MASTERS = ['彼得·林奇', '菲利普·费雪', '托马斯·罗·普莱斯', '威廉·欧奈尔', '约翰·聂夫', '谢尔比·戴维斯', '查克·阿克里', '特里·史密斯', '尼克·特雷恩', '弗朗索瓦·罗雄']
UNIVERSE = ['NVDA', 'MSFT', 'AMZN', 'META', 'GOOGL', 'AVGO', 'COST', 'LLY', 'V', 'MA']
RULES = ['盈利持续增长', 'PEG 不过高', '负债可控', '买自己能理解的公司', '组合分散，定期复盘']


def moving_average(values: list[float], window: int) -> float:
    if window <= 0:
        raise ValueError("window must be positive")
    sample = values[-window:]
    return sum(sample) / len(sample)


def momentum(values: list[float], lookback: int = 20) -> float:
    if len(values) <= lookback or values[-lookback - 1] == 0:
        return 0.0
    return values[-1] / values[-lookback - 1] - 1.0


def growth_score(**kwargs: float) -> float:
    """Return a simple 0-100 research score from named factors.

    Unknown factors are ignored so beginners can add data gradually.
    Positive factors raise the score; risk factors lower it.
    """
    positive = ["roe", "fcf_yield", "moat", "growth", "trend", "carry", "liquidity"]
    negative = ["debt", "peg", "volatility", "drawdown"]
    score = 50.0
    for key in positive:
        score += float(kwargs.get(key, 0.0))
    for key in negative:
        score -= float(kwargs.get(key, 0.0))
    return max(0.0, min(100.0, score))


def position_size(capital: float, risk_pct: float, stop_distance_pct: float) -> float:
    """Risk-based position size. Example: risk 1% with a 5% stop."""
    if capital <= 0 or risk_pct <= 0 or stop_distance_pct <= 0:
        return 0.0
    return capital * risk_pct / stop_distance_pct
