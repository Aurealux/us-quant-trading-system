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

HEARTBEAT_FILE = Path("heartbeat_log.csv")
ASSET_CLASS = "us_stock"
STRATEGY_VERSION = "v1-2026-12-22"
# Heartbeat history lives in state.json (committed by the workflow every run)
# and heartbeat_log.csv is regenerated from it, so no workflow change is needed.
HEARTBEAT_KEEP = 2000
EXPECTED_GAP_MINUTES = 15
DELAYED_GAP_MINUTES = 45


def market_status(now_dt) -> str:
    """Rough session check: us_stock by New York hours, forex weekend, crypto 24h."""
    if ASSET_CLASS == "crypto":
        return "OPEN_24H"
    if ASSET_CLASS == "forex":
        # FX roughly closes Fri ~21:00 UTC and reopens Sun ~21:00 UTC.
        wd, hour = now_dt.weekday(), now_dt.hour
        if wd == 5 or (wd == 4 and hour >= 21) or (wd == 6 and hour < 21):
            return "CLOSED_WEEKEND"
        return "OPEN"
    try:
        from zoneinfo import ZoneInfo
        et = now_dt.astimezone(ZoneInfo("America/New_York"))
    except Exception:
        et = now_dt
    if et.weekday() >= 5:
        return "CLOSED_WEEKEND"
    mins = et.hour * 60 + et.minute
    if 9 * 60 + 30 <= mins < 16 * 60:
        return "OPEN"
    if 4 * 60 <= mins < 9 * 60 + 30:
        return "PRE_MARKET"
    if 16 * 60 <= mins < 20 * 60:
        return "AFTER_HOURS"
    return "CLOSED"


def _parse_dt(text):
    try:
        return datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except Exception:
        return None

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
    started = datetime.now(timezone.utc)
    now = started.isoformat()
    state = load_state()
    cash = float(state["cash"])
    positions = state["positions"]
    trades = state["trades"]
    session = market_status(started)
    session_closed = not session.startswith("OPEN")  # pre/after-hours count as closed for trading

    fetch_error = ""
    try:
        prices = fetch_prices()
    except Exception as exc:  # heartbeat must be written even when the source fails
        prices, fetch_error = {}, f"{type(exc).__name__}: {exc}"
    fetched_at = datetime.now(timezone.utc).isoformat()
    coverage = len(prices) / len(SYMBOLS) if SYMBOLS else 0.0

    last_dt = _parse_dt(state.get("last_run"))
    gap_minutes = round((started - last_dt).total_seconds() / 60, 1) if last_dt else None

    if session_closed:
        data_status = "SESSION_CLOSED"
    elif not prices or coverage < 0.5:
        data_status = "STALE"
    elif gap_minutes is not None and gap_minutes > DELAYED_GAP_MINUTES:
        data_status = "DELAYED"
    else:
        data_status = "FRESH"
    # Only fresh (or merely late-scheduled but freshly fetched) data may trade.
    tradable = data_status in ("FRESH", "DELAYED") and bool(prices)
    if not prices:
        prices = dict(state.get("last_prices") or {})

    if tradable:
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

    first_run = state.get("first_run_date")
    if not first_run:
        seed = _parse_dt(trades[0]["time"]) if trades else last_dt
        first_run = (seed or started).date().isoformat()
    forward_days = (started.date() - datetime.fromisoformat(first_run).date()).days + 1

    heartbeat = {
        "started_utc": now, "fetched_utc": fetched_at, "asset_class": ASSET_CLASS,
        "price_source": "mock" if os.environ.get("PAPER_MOCK") == "1" else SOURCE,
        "market_status": session, "data_status": data_status,
        "coverage": round(coverage, 3), "gap_minutes": gap_minutes,
        "equity": round(equity, 2), "provisional": not tradable,
        "fetch_error": fetch_error,
    }
    history = list(state.get("heartbeat_history") or [])
    history.append(heartbeat)
    history = history[-HEARTBEAT_KEEP:]

    state.update({"cash": cash, "positions": positions, "peak_equity": peak, "trades": trades,
                  "runs": int(state.get("runs", 0)) + 1, "last_run": now, "last_prices": prices,
                  "equity": equity, "drawdown": drawdown,
                  "first_run_date": first_run, "forward_days": forward_days,
                  "strategy_version": state.get("strategy_version") or STRATEGY_VERSION,
                  "data_quality": {k: heartbeat[k] for k in
                                   ("data_status", "market_status", "price_source", "fetched_utc",
                                    "coverage", "gap_minutes", "provisional", "fetch_error")},
                  "heartbeat_history": history})
    STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2) + chr(10), encoding="utf-8")

    fields = ["started_utc", "fetched_utc", "asset_class", "price_source", "market_status",
              "data_status", "coverage", "gap_minutes", "equity", "provisional", "fetch_error"]
    with HEARTBEAT_FILE.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in history:
            writer.writerow({k: row.get(k, "") for k in fields})

    new_file = not LOG_FILE.exists()
    with LOG_FILE.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        if new_file:
            writer.writerow(["time_utc", "equity", "cash", "holdings", "drawdown", "positions", "prices_json"])
        writer.writerow([now, f"{equity:.2f}", f"{cash:.2f}", f"{holdings:.2f}", f"{drawdown:.6f}", len(positions), json.dumps(prices, sort_keys=True)])

    print(f"{now} equity={equity:.2f} cash={cash:.2f} drawdown={drawdown:.2%} positions={len(positions)} "
          f"data={data_status} market={session} forward_days={forward_days}")
    print("Paper trading only. No real orders placed.")


if __name__ == "__main__":
    main()
