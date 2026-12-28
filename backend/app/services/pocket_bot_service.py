"""Pocket Option strategy runner. Users activate a strategy; they do not Buy or Sell by hand."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.pocketoption import PocketOptionConnector, pocket_asset
from app.models.entities import Account, PocketBot, Position, User
from app.services.account_service import load_credentials

_MONEY = Decimal("0.01")
_RECOVERY = {"off", "martingale", "soros"}


class PocketBotError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_table(db: Session) -> None:
    PocketBot.__table__.create(bind=db.get_bind(), checkfirst=True)


def moving_average(closes: list[Decimal], period: int) -> Decimal | None:
    if period < 1 or len(closes) < period:
        return None
    window = closes[-period:]
    return (sum(window, Decimal("0")) / Decimal(period)).quantize(Decimal("0.00001"), rounding=ROUND_DOWN)


def signal_from_close(close: Decimal, average: Decimal) -> str:
    if close > average:
        return "buy"
    if close < average:
        return "sell"
    return ""


def next_stake_after_result(
    *,
    recovery: str,
    result: str,
    base_stake: Decimal,
    current_stake: Decimal,
    profit: Decimal,
    multiplier: Decimal,
    gale_limit: int,
    gale_step: int,
    soros_step: int,
) -> tuple[Decimal, int, int, str]:
    method = recovery if recovery in _RECOVERY else "off"
    if method == "martingale" and result == "loss":
        step = gale_step + 1
        if step > max(1, gale_limit):
            return base_stake, 0, 0, "waiting"
        stake = (current_stake * multiplier).quantize(_MONEY, rounding=ROUND_DOWN)
        return stake, step, 0, "recovering"
    if method == "soros" and result == "win":
        step = soros_step + 1
        if step > max(1, gale_limit):
            return base_stake, 0, 0, "waiting"
        stake = (current_stake + max(profit, Decimal("0"))).quantize(_MONEY, rounding=ROUND_DOWN)
        if stake <= 0:
            stake = base_stake
        return stake, 0, step, "recovering"
    return base_stake, 0, 0, "waiting"


def bot_payload(row: PocketBot | None, account: Account) -> dict:
    if row is None:
        return {
            "account_id": str(account.id),
            "active": False,
            "strategy": "moving_average",
            "asset": "EURUSD",
            "ma_period": 20,
            "candle_seconds": 60,
            "expiry_seconds": 60,
            "base_stake": "1.00",
            "current_stake": "1.00",
            "recovery": "off",
            "multiplier": "2",
            "gale_limit": 3,
            "gale_step": 0,
            "soros_step": 0,
            "status": "idle",
            "last_signal": "",
            "last_close": "",
            "last_ma": "",
            "last_side": "",
            "last_result": "",
            "last_profit": "",
            "open_ticket": "",
            "refresh_seconds": 30,
        }
    return {
        "account_id": str(row.account_id),
        "active": bool(row.active),
        "strategy": row.strategy or "moving_average",
        "asset": row.asset or "EURUSD",
        "ma_period": int(row.ma_period or 20),
        "candle_seconds": int(row.candle_seconds or 60),
        "expiry_seconds": int(row.expiry_seconds or 60),
        "base_stake": format(Decimal(row.base_stake or 1).quantize(_MONEY), "f"),
        "current_stake": format(Decimal(row.current_stake or row.base_stake or 1).quantize(_MONEY), "f"),
        "recovery": row.recovery or "off",
        "multiplier": format(Decimal(row.multiplier or 2), "f"),
        "gale_limit": int(row.gale_limit or 3),
        "gale_step": int(row.gale_step or 0),
        "soros_step": int(row.soros_step or 0),
        "status": row.status or "idle",
        "last_signal": row.last_signal or "",
        "last_close": row.last_close or "",
        "last_ma": row.last_ma or "",
        "last_side": row.last_side or "",
        "last_result": row.last_result or "",
        "last_profit": row.last_profit or "",
        "open_ticket": row.open_ticket or "",
        "refresh_seconds": 30,
    }


def get_bot(db: Session, account: Account) -> PocketBot | None:
    ensure_table(db)
    return db.get(PocketBot, account.id)


def save_settings(db: Session, user: User, account: Account, payload: dict) -> dict:
    row = _row(db, user, account)
    if row.active:
        raise PocketBotError(400, "Stop the strategy before changing settings")
    asset = pocket_asset(str(payload.get("asset") or row.asset or "EURUSD"))
    if not asset:
        raise PocketBotError(400, "Enter an asset")
    try:
        period = int(payload.get("ma_period") or row.ma_period or 20)
        expiry = int(payload.get("expiry_seconds") or row.expiry_seconds or 60)
        gales = int(payload.get("gale_limit") or row.gale_limit or 3)
        stake = Decimal(str(payload.get("base_stake") or row.base_stake or "1"))
        multiplier = Decimal(str(payload.get("multiplier") or row.multiplier or "2"))
    except Exception as exc:
        raise PocketBotError(400, "Enter valid strategy settings") from exc
    recovery = str(payload.get("recovery") or row.recovery or "off").strip().lower()
    if recovery not in _RECOVERY:
        raise PocketBotError(400, "Choose Off, Martingale, or Soros")
    if period < 2 or period > 100:
        raise PocketBotError(400, "Moving average length must be between 2 and 100")
    if expiry < 60 or expiry > 3600:
        raise PocketBotError(400, "Expiry must be between 1 minute and 1 hour")
    if stake <= 0:
        raise PocketBotError(400, "Enter a base stake")
    if multiplier < Decimal("1.1") or multiplier > Decimal("5"):
        raise PocketBotError(400, "Martingale multiplier must be between 1.1 and 5")
    if gales < 1 or gales > 10:
        raise PocketBotError(400, "Choose between 1 and 10 recovery steps")
    row.asset = asset.replace("_otc", "") if not asset.endswith("_otc") else asset
    row.strategy = "moving_average"
    row.ma_period = period
    row.candle_seconds = 60
    row.expiry_seconds = expiry
    row.base_stake = stake.quantize(_MONEY, rounding=ROUND_DOWN)
    row.current_stake = row.base_stake
    row.recovery = recovery
    row.multiplier = multiplier
    row.gale_limit = gales
    row.gale_step = 0
    row.soros_step = 0
    row.status = "idle"
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return bot_payload(row, account)


def activate(db: Session, user: User, account: Account, payload: dict | None = None) -> dict:
    if payload:
        save_settings(db, user, account, payload)
    row = _row(db, user, account)
    row.active = True
    row.status = "waiting"
    row.current_stake = row.base_stake
    row.gale_step = 0
    row.soros_step = 0
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return bot_payload(row, account)


def stop(db: Session, user: User, account: Account) -> dict:
    row = _row(db, user, account)
    row.active = False
    row.status = "idle" if not row.open_ticket else "in_trade"
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return bot_payload(row, account)


def tick_all(db: Session) -> None:
    ensure_table(db)
    rows = db.scalars(select(PocketBot).where(PocketBot.active.is_(True))).all()
    for row in rows:
        account = db.get(Account, row.account_id)
        user = db.get(User, row.user_id)
        if account is None or user is None or account.connection_method != "pocketoption":
            row.active = False
            row.status = "idle"
            continue
        try:
            tick_one(db, user, account, row)
        except Exception:
            row.status = "waiting"
    db.flush()


def tick_one(db: Session, user: User, account: Account, row: PocketBot) -> None:
    if row.open_ticket:
        closed = _settle_open(db, account, row)
        if not closed:
            row.status = "in_trade"
            return
        if not row.active:
            row.status = "idle"
            return
    if not row.active:
        row.status = "idle"
        return
    credentials = load_credentials(db, account.id)
    candles = PocketOptionConnector().fetch_candles(
        credentials,
        symbol=row.asset,
        period=int(row.candle_seconds or 60),
        count=max(int(row.ma_period or 20) + 5, 30),
    )
    closed_candles = _closed_candles(candles, int(row.candle_seconds or 60))
    if len(closed_candles) < int(row.ma_period or 20):
        row.status = "waiting"
        return
    last = closed_candles[-1]
    stamp = int(last["time"])
    if stamp <= int(row.last_candle_time or 0):
        row.status = "recovering" if row.gale_step or row.soros_step else "waiting"
        return
    closes = [Decimal(str(item["close"])) for item in closed_candles]
    average = moving_average(closes, int(row.ma_period or 20))
    close = closes[-1]
    side = signal_from_close(close, average) if average is not None else ""
    row.last_candle_time = stamp
    row.last_close = format(close, "f")
    row.last_ma = "" if average is None else format(average, "f")
    row.last_signal = side
    if not side:
        row.status = "waiting"
        return
    from app.services.order_service import OrderError, place_order

    try:
        placed = place_order(
            db,
            user,
            account,
            {
                "action": "open",
                "symbol": row.asset,
                "side": side,
                "volume": str(row.current_stake or row.base_stake),
                "duration": int(row.expiry_seconds or 60),
            },
            actor="strategy",
        )
    except OrderError:
        row.status = "waiting"
        return
    ticket = str((placed or {}).get("order_id") or (placed or {}).get("position_id") or "")
    row.open_ticket = ticket
    row.last_side = side
    row.status = "in_trade"
    row.updated_at = datetime.now(timezone.utc)


def _settle_open(db: Session, account: Account, row: PocketBot) -> bool:
    ticket = str(row.open_ticket or "")
    open_row = db.scalar(select(Position).where(Position.account_id == account.id, Position.ticket == ticket, Position.status == "open"))
    credentials = load_credentials(db, account.id)
    live = []
    try:
        live = PocketOptionConnector().fetch_positions(credentials)
    except Exception:
        live = []
    still_open = any(str(item.ticket) == ticket for item in live) or open_row is not None
    if still_open and open_row is not None:
        age = 0
        if open_row.open_time is not None:
            opened = open_row.open_time if open_row.open_time.tzinfo else open_row.open_time.replace(tzinfo=timezone.utc)
            age = (datetime.now(timezone.utc) - opened).total_seconds()
        if age < int(row.expiry_seconds or 60) + 5:
            return False
    if still_open and open_row is None and any(str(item.ticket) == ticket for item in live):
        return False
    profit = Decimal("0")
    if open_row is not None:
        profit = Decimal(open_row.profit or 0)
        open_row.status = "closed"
    elif live:
        match = next((item for item in live if str(item.ticket) == ticket), None)
        if match is not None:
            profit = Decimal(match.profit or 0)
    result = "win" if profit > 0 else "loss"
    stake, gale_step, soros_step, status = next_stake_after_result(
        recovery=row.recovery,
        result=result,
        base_stake=Decimal(row.base_stake or 1),
        current_stake=Decimal(row.current_stake or row.base_stake or 1),
        profit=profit,
        multiplier=Decimal(row.multiplier or 2),
        gale_limit=int(row.gale_limit or 3),
        gale_step=int(row.gale_step or 0),
        soros_step=int(row.soros_step or 0),
    )
    row.current_stake = stake
    row.gale_step = gale_step
    row.soros_step = soros_step
    row.last_result = result
    row.last_profit = format(profit, "f")
    row.open_ticket = ""
    row.status = status if row.active else "idle"
    row.updated_at = datetime.now(timezone.utc)
    return True


def _closed_candles(candles: list[dict], period: int) -> list[dict]:
    if not candles:
        return []
    now = int(datetime.now(timezone.utc).timestamp())
    width = max(1, period)
    closed = [row for row in candles if int(row.get("time") or 0) + width <= now]
    return closed or candles[:-1]


def _row(db: Session, user: User, account: Account) -> PocketBot:
    ensure_table(db)
    if account.connection_method != "pocketoption":
        raise PocketBotError(400, "This is not a Pocket Option account")
    row = db.get(PocketBot, account.id)
    if row is None:
        row = PocketBot(
            account_id=account.id,
            organization_id=account.organization_id,
            user_id=user.id,
            base_stake=Decimal("1"),
            current_stake=Decimal("1"),
        )
        db.add(row)
        db.flush()
    return row
