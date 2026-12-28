"""Recover a live MetaAPI book when the terminal snapshot is stuck at zero."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from app.connectors.normalize import NormalizeError, normalize_position
from app.connectors.types import NormalizedAccount, NormalizedPosition

_IN = {"DEAL_ENTRY_IN", "ENTRY_IN"}
_OUT = {"DEAL_ENTRY_OUT", "DEAL_ENTRY_OUT_BY", "ENTRY_OUT"}
_DEAL_LOOKBACK_DAYS = 7
_SPEC_TTL_SECONDS = 300.0
_QUOTE_TIMEOUT = 3.0
_spec_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def snapshot_is_zero(info: NormalizedAccount | None) -> bool:
    if info is None:
        return True
    return (info.balance or 0) == 0 and (info.equity or 0) == 0


def recover_metaapi_book(connector, credentials: dict, positions: list | None, info: NormalizedAccount | None, *, force: bool = False):
    """Refresh a stale MetaAPI snapshot, then rebuild balance and trades from deal history."""
    missing_positions = positions is None
    live_positions = list(positions or [])
    live_info = info
    explicit_zero = info is not None and snapshot_is_zero(info)
    if force:
        live_positions, live_info = _refresh_snapshot(connector, credentials, live_positions, live_info)
    deals = []
    open_from_deals: list[NormalizedPosition] = []
    recovered_balance = None
    needs_deals = force or missing_positions or explicit_zero or (live_info is not None and snapshot_is_zero(live_info))
    if needs_deals:
        deals = _load_deals(connector, credentials)
        open_from_deals = positions_from_deals(deals, getattr(connector, "name", "metaapi"))
        recovered_balance = balance_from_deals(deals)
    stale_positions = missing_positions or (not live_positions and bool(open_from_deals))
    stale_money = live_info is not None and snapshot_is_zero(live_info) and recovered_balance is not None and recovered_balance > 0
    recovered = False
    if stale_positions and open_from_deals:
        live_positions = _price_positions(connector, credentials, open_from_deals)
        recovered = True
    if (explicit_zero or force or stale_money) and recovered_balance is not None and recovered_balance > 0 and (live_info is None or snapshot_is_zero(live_info)):
        floating = sum((Decimal(row.profit or 0) for row in live_positions), Decimal("0"))
        live_info = NormalizedAccount(
            balance=recovered_balance,
            equity=recovered_balance + floating,
            margin=Decimal("0") if live_info is None else (live_info.margin or Decimal("0")),
            free_margin=recovered_balance + floating,
            margin_level=None if live_info is None else live_info.margin_level,
            currency="USD" if live_info is None else (live_info.currency or "USD"),
        )
        recovered = True
    if missing_positions and not live_positions and not recovered:
        return None, live_info, False
    return live_positions, live_info, recovered


def positions_from_deals(deals: list | None, account_id: str | None = None) -> list[NormalizedPosition]:
    books: dict[str, dict] = {}
    for deal in _sorted_deals(deals):
        position_id = str(deal.get("positionId") or deal.get("position_id") or "").strip()
        if not position_id:
            continue
        entry = str(deal.get("entryType") or deal.get("entry_type") or "")
        volume = _dec(deal.get("volume"))
        if entry in _IN or (not entry and position_id not in books and _trade_side(deal)):
            books[position_id] = {
                "deal": deal,
                "volume": volume,
            }
            continue
        if entry in _OUT and position_id in books:
            books[position_id]["volume"] = books[position_id]["volume"] - volume
            if books[position_id]["volume"] <= 0:
                books.pop(position_id, None)
    found: list[NormalizedPosition] = []
    for position_id, row in books.items():
        deal = row["deal"]
        side = _trade_side(deal)
        if not side or row["volume"] <= 0:
            continue
        price = deal.get("price") or deal.get("openPrice") or "0"
        try:
            found.append(
                normalize_position(
                    {
                        "ticket": position_id,
                        "symbol": deal.get("symbol"),
                        "side": side,
                        "volume": str(row["volume"]),
                        "entry_price": str(price),
                        "current_price": str(deal.get("currentPrice") or price),
                        "stop_loss": deal.get("stopLoss") or deal.get("sl"),
                        "take_profit": deal.get("takeProfit") or deal.get("tp"),
                        "profit": deal.get("profit") or "0",
                        "swap": deal.get("swap") or "0",
                        "commission": deal.get("commission") or "0",
                        "open_time": deal.get("time") or deal.get("brokerTime"),
                        "magic": deal.get("magic") or 0,
                        "comment": deal.get("comment") or "",
                    },
                    account_id,
                )
            )
        except (NormalizeError, InvalidOperation, ValueError):
            continue
    return found


def balance_from_deals(deals: list | None) -> Decimal | None:
    """Rebuild cash from the latest deposit when the terminal snapshot is stuck at zero."""
    rows = _sorted_deals(deals)
    if not rows:
        return None
    cash = Decimal("0")
    started = False
    for deal in rows:
        kind = str(deal.get("type") or "").upper()
        if "BALANCE" in kind:
            profit = _dec(deal.get("profit"))
            if profit > 0:
                cash = profit
                started = True
            else:
                started = False
                cash = Decimal("0")
            continue
        if started:
            cash += _deal_money(deal)
    if started and cash > 0:
        return cash
    return None


def _refresh_snapshot(connector, credentials: dict, positions: list, info: NormalizedAccount | None):
    fetch_positions = getattr(connector, "fetch_positions", None)
    fetch_account = getattr(connector, "fetch_account", None)
    if fetch_positions is not None:
        try:
            refreshed = _invoke(fetch_positions, credentials, refresh=True)
            if refreshed is not None:
                positions = list(refreshed)
        except Exception:
            pass
    if fetch_account is not None:
        try:
            refreshed_info = _invoke(fetch_account, credentials, refresh=True)
            if refreshed_info is not None and not snapshot_is_zero(refreshed_info):
                info = refreshed_info
        except Exception:
            pass
    return positions, info


def _load_deals(connector, credentials: dict) -> list[dict]:
    fetch = getattr(connector, "fetch_deals", None)
    if fetch is None:
        return []
    end = datetime.now(timezone.utc)
    start = end - timedelta(days=_DEAL_LOOKBACK_DAYS)
    try:
        rows = fetch(credentials, start, end)
    except Exception:
        return []
    return [row for row in rows if isinstance(row, dict)]


def floating_profit(side: str, entry: Decimal, current: Decimal, volume: Decimal, spec: dict | None = None) -> Decimal:
    """Mark an open trade to the live bid or ask."""
    if entry <= 0 or current <= 0 or volume <= 0:
        return Decimal("0")
    diff = (current - entry) if str(side).lower() == "buy" else (entry - current)
    spec = spec or {}
    tick = _dec(spec.get("tick_size"))
    tick_value = _dec(spec.get("tick_value"))
    contract = _dec(spec.get("contract_size"))
    if tick > 0 and tick_value > 0:
        return (diff / tick) * tick_value * volume
    if contract > 0:
        return diff * contract * volume
    return diff * volume


def _cached_spec(connector, credentials: dict, symbol: str) -> dict:
    fetch_spec = getattr(connector, "fetch_symbol_spec", None)
    if fetch_spec is None:
        return {}
    key = (str(credentials.get("metaapi_account_id") or ""), symbol)
    now = time.monotonic()
    hit = _spec_cache.get(key)
    if hit and now - hit[0] < _SPEC_TTL_SECONDS:
        return hit[1]
    try:
        spec = _invoke_spec(fetch_spec, credentials, symbol) or {}
    except Exception:
        spec = hit[1] if hit else {}
    _spec_cache[key] = (now, spec if isinstance(spec, dict) else {})
    return _spec_cache[key][1]


def _invoke_spec(fetch_spec, credentials: dict, symbol: str):
    try:
        return fetch_spec(credentials, symbol, timeout=_QUOTE_TIMEOUT)
    except TypeError:
        return fetch_spec(credentials, symbol)


def _invoke_quote(fetch_quote, credentials: dict, symbol: str):
    try:
        return fetch_quote(credentials, symbol, timeout=_QUOTE_TIMEOUT)
    except TypeError:
        return fetch_quote(credentials, symbol)


def _has_spec(spec: dict | None) -> bool:
    spec = spec or {}
    return _dec(spec.get("tick_size")) > 0 and _dec(spec.get("tick_value")) > 0 or _dec(spec.get("contract_size")) > 0


def price_positions(connector, credentials: dict, positions: list[NormalizedPosition]) -> list[NormalizedPosition]:
    fetch_quote = getattr(connector, "fetch_quote", None)
    if fetch_quote is None:
        return positions
    specs: dict[str, dict] = {}
    for position in positions:
        try:
            quote = _invoke_quote(fetch_quote, credentials, position.symbol)
        except Exception:
            continue
        price = quote.bid if position.side == "sell" else quote.ask
        if not price or price <= 0:
            continue
        position.current_price = price
        spec = specs.get(position.symbol)
        if spec is None:
            spec = _cached_spec(connector, credentials, position.symbol)
            specs[position.symbol] = spec
        if _has_spec(spec) or Decimal(position.profit or 0) == 0:
            position.profit = floating_profit(position.side, position.entry_price, price, position.volume, spec)
    return positions


def _price_positions(connector, credentials: dict, positions: list[NormalizedPosition]) -> list[NormalizedPosition]:
    return price_positions(connector, credentials, positions)


def _invoke(fetch, credentials: dict, refresh: bool = False):
    if not refresh:
        return fetch(credentials)
    try:
        return fetch(credentials, refresh=True)
    except TypeError:
        return fetch(credentials)


def _sorted_deals(deals: list | None) -> list[dict]:
    rows = [deal for deal in deals or [] if isinstance(deal, dict)]
    return sorted(rows, key=lambda deal: str(deal.get("time") or deal.get("brokerTime") or ""))


def _trade_side(deal: dict) -> str:
    kind = str(deal.get("type") or deal.get("side") or "").upper()
    if "SELL" in kind:
        return "sell"
    if "BUY" in kind:
        return "buy"
    return ""


def _deal_money(deal: dict) -> Decimal:
    total = Decimal("0")
    for key in ("profit", "commission", "swap", "fee"):
        total += _dec(deal.get(key))
    return total


def _dec(value: object) -> Decimal:
    if value in (None, ""):
        return Decimal("0")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return Decimal("0")
