"""Public market candles for the phone chart. No broker login is used."""

from __future__ import annotations

import asyncio
import concurrent.futures
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx

_TIMEFRAMES = {
    "1m": 60,
    "5m": 300,
    "15m": 900,
    "30m": 1800,
    "1h": 3600,
    "4h": 14400,
    "1d": 86400,
    "1w": 86400,
}
_YAHOO_INTERVAL = {
    "1m": "1m",
    "5m": "5m",
    "15m": "15m",
    "30m": "30m",
    "1h": "60m",
    "4h": "60m",
    "1d": "1d",
    "1w": "1wk",
}
_YAHOO_RANGE = {
    "1m": "1d",
    "5m": "5d",
    "15m": "5d",
    "30m": "1mo",
    "1h": "1mo",
    "4h": "3mo",
    "1d": "1y",
    "1w": "5y",
}
_DERIV_WS = "wss://ws.derivws.com/websockets/v3?app_id=1089"


class MarketCandleError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def deriv_symbol(symbol: str) -> str:
    text = re.sub(r"\s+", " ", str(symbol or "")).strip()
    if not text:
        raise MarketCandleError(400, "Choose a symbol")
    upper = text.upper()
    compact = re.sub(r"[^A-Z0-9]", "", upper)
    one_second = "1S" in compact or "(1S)" in upper or "1 S" in upper
    vol = re.search(r"VOLATILITY\s*(\d+)", upper)
    if vol:
        size = vol.group(1)
        return f"1HZ{size}V" if one_second else f"R_{size}"
    jump = re.search(r"JUMP\s*(\d+)", upper)
    if jump:
        return f"JD{jump.group(1)}"
    if compact in {"XAUUSD", "GOLD", "XAU"}:
        return "frxXAUUSD"
    if compact in {"XAGUSD", "SILVER"}:
        return "frxXAGUSD"
    if compact.startswith("FRX") or compact.startswith("R") or compact.startswith("JD") or compact.startswith("1HZ"):
        return text if text.startswith(("R_", "JD", "1HZ", "frx")) else compact
    if re.fullmatch(r"[A-Z]{6}", compact):
        return f"frx{compact}"
    return text


def yahoo_symbol(symbol: str) -> str | None:
    mapped = deriv_symbol(symbol)
    if mapped == "frxXAUUSD":
        return "GC=F"
    if mapped == "frxXAGUSD":
        return "SI=F"
    if mapped.startswith("frx") and len(mapped) == 9:
        return f"{mapped[3:]}=X"
    return None


def _dec(value: object) -> str:
    try:
        return str(Decimal(str(value)))
    except (InvalidOperation, ValueError) as exc:
        raise MarketCandleError(502, "Market candles are not available") from exc


def _candle(time_value: object, open_: object, high: object, low: object, close: object, volume: object = 0) -> dict:
    stamp = int(time_value)
    if stamp > 10_000_000_000:
        stamp //= 1000
    return {
        "time": stamp,
        "open": _dec(open_),
        "high": _dec(high),
        "low": _dec(low),
        "close": _dec(close),
        "volume": _dec(volume or 0),
    }


def _weekly(rows: list[dict]) -> list[dict]:
    weeks: dict[int, dict] = {}
    for row in rows:
        stamp = int(row["time"])
        week = stamp - (stamp % 604800)
        current = weeks.get(week)
        if current is None:
            weeks[week] = {**row, "time": week}
            continue
        current["high"] = _dec(max(Decimal(current["high"]), Decimal(row["high"])))
        current["low"] = _dec(min(Decimal(current["low"]), Decimal(row["low"])))
        current["close"] = row["close"]
        current["volume"] = _dec(Decimal(current["volume"]) + Decimal(row["volume"]))
    return [weeks[key] for key in sorted(weeks)]


def _resample_hours(rows: list[dict], hours: int) -> list[dict]:
    width = hours * 3600
    buckets: dict[int, dict] = {}
    for row in rows:
        stamp = int(row["time"])
        bucket = stamp - (stamp % width)
        current = buckets.get(bucket)
        if current is None:
            buckets[bucket] = {**row, "time": bucket}
            continue
        current["high"] = _dec(max(Decimal(current["high"]), Decimal(row["high"])))
        current["low"] = _dec(min(Decimal(current["low"]), Decimal(row["low"])))
        current["close"] = row["close"]
        current["volume"] = _dec(Decimal(current["volume"]) + Decimal(row["volume"]))
    return [buckets[key] for key in sorted(buckets)]


async def _deriv_candles(symbol: str, timeframe: str, limit: int) -> list[dict]:
    import websockets

    granularity = _TIMEFRAMES[timeframe]
    count = min(1000, max(limit, 50) * (7 if timeframe == "1w" else 1))
    payload = {
        "ticks_history": deriv_symbol(symbol),
        "adjust_start_time": 1,
        "count": count,
        "end": "latest",
        "style": "candles",
        "granularity": granularity,
    }
    async with websockets.connect(_DERIV_WS, open_timeout=12, close_timeout=4) as ws:
        await ws.send(json.dumps(payload))
        raw = await asyncio.wait_for(ws.recv(), timeout=12)
    body = json.loads(raw)
    if body.get("error"):
        raise MarketCandleError(502, "Market candles are not available")
    rows = []
    for item in body.get("candles") or []:
        rows.append(
            _candle(
                item.get("epoch"),
                item.get("open"),
                item.get("high"),
                item.get("low"),
                item.get("close"),
                item.get("volume") or 0,
            )
        )
    rows.sort(key=lambda row: row["time"])
    if timeframe == "1w":
        rows = _weekly(rows)
    return rows[-limit:]


def _yahoo_candles(symbol: str, timeframe: str, limit: int) -> list[dict]:
    ticker = yahoo_symbol(symbol)
    if not ticker:
        raise MarketCandleError(502, "Market candles are not available")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
    response = httpx.get(
        url,
        params={"interval": _YAHOO_INTERVAL[timeframe], "range": _YAHOO_RANGE[timeframe]},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    response.raise_for_status()
    result = ((response.json().get("chart") or {}).get("result") or [None])[0]
    if not result:
        raise MarketCandleError(502, "Market candles are not available")
    stamps = result.get("timestamp") or []
    quote = ((result.get("indicators") or {}).get("quote") or [{}])[0]
    rows = []
    for index, stamp in enumerate(stamps):
        values = [quote.get(name, [None])[index] if index < len(quote.get(name) or []) else None for name in ("open", "high", "low", "close")]
        if any(value is None for value in values):
            continue
        volume = 0
        volumes = quote.get("volume") or []
        if index < len(volumes) and volumes[index] is not None:
            volume = volumes[index]
        rows.append(_candle(stamp, values[0], values[1], values[2], values[3], volume))
    if timeframe == "4h":
        rows = _resample_hours(rows, 4)
    return rows[-limit:]


def _run(coro, timeout: float = 16):
    def go():
        return asyncio.run(coro)

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return go()
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(go).result(timeout=timeout)


def fetch_market_candles(symbol: str, timeframe: str = "1h", limit: int = 300) -> dict:
    frame = str(timeframe or "1h").strip()
    if frame not in _TIMEFRAMES:
        raise MarketCandleError(400, "Choose a supported timeframe")
    if not str(symbol or "").strip():
        raise MarketCandleError(400, "Choose a symbol")
    rows: list[dict] = []
    try:
        rows = _run(_deriv_candles(symbol, frame, limit))
    except Exception:
        rows = []
    if not rows:
        try:
            rows = _yahoo_candles(symbol, frame, limit)
        except Exception as exc:
            raise MarketCandleError(502, "Market candles are not available") from exc
    if not rows:
        raise MarketCandleError(502, "Market candles are not available")
    return {
        "symbol": symbol,
        "timeframe": frame,
        "source": "market",
        "as_of": datetime.now(timezone.utc).isoformat(),
        "candles": rows,
    }
