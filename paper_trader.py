#!/usr/bin/env python3
"""Forward paper trading with current prices only.

No historical data is downloaded. Prices recorded from the first run onward
are stored in this repository (state.json and paper_log.csv).
No real orders are placed.
"""
from __future__ import annotations

import csv
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

SOURCE = 'stooq'
SYMBOLS = {'NVDA': 'nvda.us', 'MSFT': 'msft.us', 'AMZN': 'amzn.us', 'META': 'meta.us', 'GOOGL': 'googl.us', 'AVGO': 'avgo.us', 'COST': 'cost.us', 'LLY': 'lly.us', 'V': 'v.us', 'MA': 'ma.us'}
STATE_FILE = Path("state.json")
LOG_FILE = Path("paper_log.csv")
INITIAL_CASH = 1_000.0
FEE_RATE = 0.0005
STOP_LOSS = -0.08
TAKE_PROFIT = 0.15


def _get_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 paper-trading-research/1.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.read().decode("utf-8", "replace")


def _yahoo_symbol(name: str) -> str:
    if name == "BRK.B":
        return "BRK-B"
    if name == "XAUUSD":
        return "GC=F"
    if len(name) == 6 and name.isalpha() and name not in {"GOOGL"}:
        return name + "=X"
    return name


def fetch_stooq() -> dict[str, float]:
    prices: dict[str, float] = {}
    for name, code in SYMBOLS.items():
        # Stooq: one symbol per request is the most reliable form.
        try:
            url = f"https://stooq.com/q/l/?s={urllib.parse.quote(code)}&f=sd2t2ohlcv&h&e=csv"
            rows = list(csv.DictReader(_get_text(url).splitlines()))
            price = float(rows[0]["Close"])
            if price > 0:
                prices[name] = price
                continue
        except Exception:
            pass
        # Fallback: Yahoo Finance current quote.
        try:
            yahoo = urllib.parse.quote(_yahoo_symbol(name), safe="")
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo}?interval=1m&range=1d"
            data = json.loads(_get_text(url))
            price = float(data["chart"]["result"][0]["meta"]["regularMarketPrice"])
            if price > 0:
                prices[name] = price
        except Exception:
            continue
    return prices


def fetch_coingecko() -> dict[str, float]:
    ids = ",".join(SYMBOLS.values())
    url = "https://api.coingecko.com/api/v3/simple/price?" + urllib.parse.urlencode(
        {"ids": ids, "vs_currencies": "usd"}
    )
    req = urllib.request.Request(url, headers={"User-Agent": "paper-trading-research/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {
        name: float(data[coin_id]["usd"])
        for name, coin_id in SYMBOLS.items()
        if coin_id in data and float(data[coin_id]["usd"]) > 0
    }


def fetch_prices() -> dict[str, float]:
    if os.environ.get("PAPER_MOCK") == "1":
        return {name: 100.0 + i for i, name in enumerate(SYMBOLS)}
    return fetch_stooq() if SOURCE == "stooq" else fetch_coingecko()


def load_state() -> dict:
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    return {"cash": INITIAL_CASH, "positions": {}, "peak_equity": INITIAL_CASH, "trades": [], "runs": 0}


def main() -> None:
    now = datetime.now(timezone.utc).isoformat()
    prices = fetch_prices()
    if not prices:
        raise SystemExit("No current prices returned; state unchanged.")
    state = load_state()
    cash = float(state["cash"])
    positions = state["positions"]
    trades = state["trades"]

    # First run: invest 90% equally across the current universe.
    if not positions and cash >= INITIAL_CASH * 0.99:
        budget = cash * 0.90 / len(prices)
        for symbol, price in prices.items():
            fee = budget * FEE_RATE
            qty = (budget - fee) / price
            positions[symbol] = {"qty": qty, "entry": price}
            cash -= budget
            trades.append({"time": now, "side": "BUY", "symbol": symbol, "price": price, "qty": qty, "fee": fee})

    # Simple risk exits, checked against current prices.
    for symbol in list(positions):
        if symbol not in prices:
            continue
        pos = positions[symbol]
        change = prices[symbol] / float(pos["entry"]) - 1.0
        if change <= STOP_LOSS or change >= TAKE_PROFIT:
            gross = float(pos["qty"]) * prices[symbol]
            fee = gross * FEE_RATE
            cash += gross - fee
            trades.append({"time": now, "side": "SELL", "symbol": symbol, "price": prices[symbol], "qty": pos["qty"], "fee": fee, "change": change})
            del positions[symbol]

    holdings = sum(float(pos["qty"]) * prices.get(symbol, float(pos["entry"])) for symbol, pos in positions.items())
    equity = cash + holdings
    peak = max(float(state.get("peak_equity", INITIAL_CASH)), equity)
    drawdown = equity / peak - 1.0 if peak else 0.0
    state.update({"cash": cash, "positions": positions, "peak_equity": peak, "trades": trades,
                  "runs": int(state.get("runs", 0)) + 1, "last_run": now, "last_prices": prices,
                  "equity": equity, "drawdown": drawdown})
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    new_file = not LOG_FILE.exists()
    with LOG_FILE.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if new_file:
            writer.writerow(["time_utc", "equity", "cash", "holdings", "drawdown", "positions", "prices_json"])
        writer.writerow([now, f"{equity:.2f}", f"{cash:.2f}", f"{holdings:.2f}", f"{drawdown:.6f}", len(positions), json.dumps(prices, sort_keys=True)])

    print(f"{now} equity={equity:.2f} cash={cash:.2f} drawdown={drawdown:.2%} positions={len(positions)}")
    print("Paper trading only. No real orders placed.")


if __name__ == "__main__":
    main()
