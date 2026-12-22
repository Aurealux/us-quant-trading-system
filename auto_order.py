#!/usr/bin/env python3
"""自动下单模块（默认关闭、默认模拟，绝不真实下单）。

安全设计：
- LIVE_TRADING 环境变量默认 false；不显式设置就永远是模拟模式。
- 即使设置 LIVE_TRADING=true，本版本也拒绝真实下单：券商/交易所
  适配层只是占位接口，未实现真实发单，必须人工审查接入后才可能启用。
- API Key 只从环境变量读取，绝不写进代码或仓库。
- 单笔限额、日亏损限额、止损、紧急停止（kill switch）全部内置。

与 paper_trader.py 的关系：
- paper_trader.py 继续按原逻辑跑模拟盘（GitHub Actions 每 15 分钟），
  本模块不改动它、不被它自动调用。
- 将来策略信号可先转成 OrderRequest 交给 AutoOrderEngine 做风控检查，
  模拟模式下只打印/记录模拟成交；实盘接入需另行开发并人工确认。

用法（模拟演示）：
    python3 auto_order.py --symbol NVDA --side buy --notional 50 --price 100
"""
from __future__ import annotations

import argparse
import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

MARKET = "us_stock"          # us_stock / forex / crypto
DEFAULT_BROKER = "Alpaca / IBKR"  # 本仓库预设适配方向（占位）


def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class RiskLimits:
    """风控限额，全部可用环境变量覆盖。"""
    max_order_usd: float = field(default_factory=lambda: _env_float("MAX_ORDER_USD", 100.0))
    daily_loss_limit_usd: float = field(default_factory=lambda: _env_float("DAILY_LOSS_LIMIT_USD", 50.0))
    stop_loss_pct: float = field(default_factory=lambda: _env_float("STOP_LOSS_PCT", 8.0))
    kill_switch_file: str = field(default_factory=lambda: os.environ.get("KILL_SWITCH_FILE", "kill_switch.txt"))


@dataclass
class OrderRequest:
    symbol: str
    side: str                 # buy / sell
    notional_usd: float       # 下单金额（美元）
    price: float              # 参考价（模拟成交价/限价参考）
    order_type: str = "market"
    market: str = MARKET

    def validate(self, limits: RiskLimits) -> None:
        if self.side not in {"buy", "sell"}:
            raise ValueError(f"side 必须是 buy/sell，收到 {self.side!r}")
        if self.notional_usd <= 0 or self.price <= 0:
            raise ValueError("notional_usd 和 price 必须为正数")
        if self.notional_usd > limits.max_order_usd:
            raise ValueError(
                f"单笔 {self.notional_usd} 美元超过限额 MAX_ORDER_USD={limits.max_order_usd}，已拒绝")


class BrokerAdapter:
    """券商/交易所适配层基类。真实发单未实现，一律拒绝。"""
    name = "base"
    key_env_vars: tuple[str, ...] = ()

    def credentials_present(self) -> bool:
        # 只检查环境变量是否存在，绝不打印/记录密钥本身。
        return all(os.environ.get(v) for v in self.key_env_vars)

    def place_live_order(self, order: OrderRequest) -> dict:
        raise RuntimeError(
            f"{self.name} 适配层为占位接口，未实现真实下单；"
            "如需实盘，必须人工审查接入代码、设置环境变量密钥并再次确认。")


class PaperBroker(BrokerAdapter):
    """模拟券商：只生成模拟成交记录，不连接任何真实账户。"""
    name = "paper"

    def place_paper_order(self, order: OrderRequest, limits: RiskLimits) -> dict:
        qty = order.notional_usd / order.price
        stop = order.price * (1 - limits.stop_loss_pct / 100) if order.side == "buy" \
            else order.price * (1 + limits.stop_loss_pct / 100)
        return {
            "order_id": f"paper-{uuid.uuid4().hex[:12]}",
            "mode": "paper", "broker": self.name, "market": order.market,
            "symbol": order.symbol, "side": order.side,
            "notional_usd": round(order.notional_usd, 2),
            "qty": round(qty, 8), "price": order.price,
            "stop_loss_price": round(stop, 6),
            "status": "simulated_filled",
            "time_utc": datetime.now(timezone.utc).isoformat(),
        }


class AlpacaAdapter(BrokerAdapter):
    """美股 Alpaca 占位。密钥环境变量：ALPACA_API_KEY / ALPACA_API_SECRET。"""
    name = "alpaca"
    key_env_vars = ("ALPACA_API_KEY", "ALPACA_API_SECRET")


class IBKRAdapter(BrokerAdapter):
    """美股盈透 IBKR 占位。密钥/连接信息只走环境变量。"""
    name = "ibkr"
    key_env_vars = ("IBKR_ACCOUNT_ID",)


class OandaAdapter(BrokerAdapter):
    """外汇 OANDA 占位。密钥环境变量：OANDA_API_TOKEN / OANDA_ACCOUNT_ID。"""
    name = "oanda"
    key_env_vars = ("OANDA_API_TOKEN", "OANDA_ACCOUNT_ID")


class BinanceAdapter(BrokerAdapter):
    """加密 Binance/CCXT 风格占位。密钥环境变量：BINANCE_API_KEY / BINANCE_API_SECRET。"""
    name = "binance_ccxt"
    key_env_vars = ("BINANCE_API_KEY", "BINANCE_API_SECRET")


ADAPTERS = {a.name: a for a in (PaperBroker(), AlpacaAdapter(), IBKRAdapter(),
                                OandaAdapter(), BinanceAdapter())}


class AutoOrderEngine:
    """统一订单入口：先风控，后（模拟）下单。"""

    def __init__(self, limits: RiskLimits | None = None,
                 state_file: str = "auto_order_state.json"):
        self.limits = limits or RiskLimits()
        self.live = _env_bool("LIVE_TRADING", False)  # 默认关闭
        self.state_file = Path(state_file)

    def kill_switch_on(self) -> bool:
        return _env_bool("EMERGENCY_STOP", False) or Path(self.limits.kill_switch_file).exists()

    def _today_loss(self) -> float:
        try:
            data = json.loads(self.state_file.read_text(encoding="utf-8"))
            if data.get("date") == date.today().isoformat():
                return float(data.get("realized_loss_usd", 0.0))
        except Exception:
            pass
        return 0.0

    def submit(self, order: OrderRequest) -> dict:
        if self.kill_switch_on():
            raise RuntimeError("紧急停止已触发（EMERGENCY_STOP 或 kill_switch.txt 存在），拒绝下单")
        order.validate(self.limits)
        if self._today_loss() >= self.limits.daily_loss_limit_usd:
            raise RuntimeError(
                f"今日亏损已达限额 DAILY_LOSS_LIMIT_USD={self.limits.daily_loss_limit_usd}，拒绝下单")
        if self.live:
            # 双保险：本版本即使显式开启 LIVE_TRADING 也不真实发单。
            adapter = next(a for a in ADAPTERS.values() if a.name != "paper")
            return adapter.place_live_order(order)
        result = PaperBroker().place_paper_order(order, self.limits)
        print("[模拟下单] " + json.dumps(result, ensure_ascii=False))
        return result


def signal_to_order(symbol: str, side: str, notional_usd: float, price: float) -> OrderRequest:
    """把策略/paper_trader 的信号转成统一订单（供将来对接，现不自动调用）。"""
    return OrderRequest(symbol=symbol, side=side, notional_usd=notional_usd, price=price)


def main() -> None:
    p = argparse.ArgumentParser(description="自动下单（默认模拟，绝不真实下单）")
    p.add_argument("--symbol", default="NVDA")
    p.add_argument("--side", choices=["buy", "sell"], default="buy")
    p.add_argument("--notional", type=float, default=50.0, help="下单金额（美元）")
    p.add_argument("--price", type=float, default=100.0, help="参考价")
    args = p.parse_args()
    engine = AutoOrderEngine()
    print(f"市场={MARKET} 预设适配={DEFAULT_BROKER} 模式={'实盘(将被拒绝)' if engine.live else '模拟'}")
    engine.submit(signal_to_order(args.symbol, args.side, args.notional, args.price))


if __name__ == "__main__":
    main()
