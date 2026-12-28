"""Phone notices for wallet, Investor, app updates, and MetaAPI stop or target hits."""

from __future__ import annotations

import logging
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import Account, AccountGrant, AppUpdatePush, DevicePushToken, Position, TradeMilestone

logger = logging.getLogger(__name__)

_update_checked_at = 0.0


def push_notice(db: Session, user_id, title: str, body: str, *, item_key: str = "") -> bool:
    from app.services.fcm_service import push_user_notice

    try:
        return push_user_notice(db, user_id, title, body, item_key=item_key)
    except Exception:
        logger.warning("event_push_failed", exc_info=True)
        return False


def notify_withdraw_approved(db: Session, user_id, amount: str, currency: str, *, transfer_id: str = "") -> bool:
    coin = _coin(currency)
    return push_notice(
        db,
        user_id,
        "Withdraw approved",
        f"Your withdrawal of {amount} {coin} was approved.",
        item_key=f"withdraw-approved:{transfer_id}" if transfer_id else "",
    )


def notify_deposit_done(db: Session, user_id, amount: str, currency: str, *, transfer_id: str = "") -> bool:
    coin = _coin(currency)
    return push_notice(
        db,
        user_id,
        "Deposit done",
        f"Your deposit of {amount} {coin} is in your wallet and available to use.",
        item_key=f"deposit-done:{transfer_id}" if transfer_id else "",
    )


def notify_investor_daily(db: Session, user_id, amount: str, day: str) -> bool:
    return push_notice(
        db,
        user_id,
        "Investor daily credit",
        f"{amount} USDT from the daily Investor result for {day} was added to your Investor balance.",
        item_key=f"investor-daily:{day}",
    )


def notify_investment_daily(db: Session, user_id, amount: str, *, day: str = "") -> bool:
    return push_notice(
        db,
        user_id,
        "Investor daily credit",
        f"{amount} USDT from the 10% daily Investor result was added to your wallet.",
        item_key=f"investment-daily:{day}" if day else "",
    )


def level_hit(side: str, price: Decimal, stop: Decimal | None, take: Decimal | None) -> str:
    """Return sl, tp, or empty when the last price reached the stop or the target."""
    if price is None or price <= 0:
        return ""
    buy = str(side or "").lower() == "buy"
    stop_hit = _reached(buy, price, stop, stop_side=True)
    take_hit = _reached(buy, price, take, stop_side=False)
    if stop_hit and take_hit:
        stop_gap = abs(price - Decimal(stop))
        take_gap = abs(price - Decimal(take))
        return "sl" if stop_gap <= take_gap else "tp"
    if stop_hit:
        return "sl"
    if take_hit:
        return "tp"
    return ""


def deal_level_hit(deals: list | None, ticket: str, side: str, stop: Decimal | None, take: Decimal | None) -> tuple[str, Decimal | None]:
    """Read the broker close deal for this ticket and return sl/tp plus the close price."""
    wanted = str(ticket or "")
    for deal in deals or []:
        if not isinstance(deal, dict):
            continue
        position_id = str(deal.get("positionId") or deal.get("position_id") or "").strip()
        if position_id != wanted:
            continue
        entry = str(deal.get("entryType") or deal.get("entry_type") or "")
        if entry and entry not in {"DEAL_ENTRY_OUT", "DEAL_ENTRY_OUT_BY", "ENTRY_OUT"}:
            continue
        reason = str(deal.get("reason") or deal.get("dealReason") or "").upper()
        price = None
        try:
            if deal.get("price") not in (None, ""):
                price = Decimal(str(deal.get("price")))
        except Exception:
            price = None
        if "SL" in reason or "STOP_LOSS" in reason or reason.endswith("STOP"):
            return "sl", price
        if "TP" in reason or "TAKE_PROFIT" in reason or "TARGET" in reason:
            return "tp", price
        if price is not None:
            hit = level_hit(side, price, stop, take)
            if hit:
                return hit, price
    return "", None


def announce_closed_level(db: Session, account: Account, position: Position, deals: list | None = None) -> str:
    if account.connection_method not in {"metaapi", "passprop"}:
        return ""
    hit, close_price = deal_level_hit(deals, position.ticket, position.side, position.stop_loss, position.take_profit)
    if not hit:
        hit = level_hit(position.side, Decimal(position.current_price or 0), position.stop_loss, position.take_profit)
        close_price = Decimal(position.current_price or 0)
    if not hit:
        return ""
    code = "slhit" if hit == "sl" else "tphit"
    existing = db.scalar(
        select(TradeMilestone.id).where(
            TradeMilestone.account_id == account.id,
            TradeMilestone.ticket == position.ticket,
            TradeMilestone.code == code,
        )
    )
    if existing is not None:
        return ""
    db.add(TradeMilestone(account_id=account.id, ticket=position.ticket, code=code))
    side = "Buy" if str(position.side).lower() == "buy" else "Sell"
    title = "Stop loss hit" if hit == "sl" else "Take profit hit"
    level = position.stop_loss if hit == "sl" else position.take_profit
    closed_at = close_price if close_price is not None else position.current_price
    body = (
        f"{side} {position.symbol} {_plain(position.volume)} ticket {position.ticket} "
        f"closed at {_plain(closed_at)}. "
        f"{'Stop' if hit == 'sl' else 'Target'} {_plain(level)}."
    )
    for user_id in _account_users(db, account.id):
        push_notice(db, user_id, title, body, item_key=f"trade-{code}:{account.id}:{position.ticket}")
    db.flush()
    return hit


def announce_app_update(db: Session) -> int:
    """Tell phones once when a newer Maestro APK is published."""
    global _update_checked_at
    import time

    now = time.monotonic()
    if now - _update_checked_at < 60:
        return 0
    _update_checked_at = now
    from app.services.app_update_service import load_manifest
    from app.services.fcm_service import push_ready

    try:
        manifest = load_manifest()
    except Exception:
        return 0
    version = str(manifest.get("version") or "").strip()
    try:
        version_code = int(manifest.get("version_code") or 0)
    except (TypeError, ValueError):
        return 0
    if not version or version_code <= 0:
        return 0
    AppUpdatePush.__table__.create(bind=db.get_bind(), checkfirst=True)
    if db.get(AppUpdatePush, version_code) is not None:
        return 0
    if not push_ready():
        return 0
    user_ids = db.scalars(select(DevicePushToken.user_id).distinct()).all()
    sent = 0
    body = f"Maestro {version} is available. Open the download page to install the update."
    for user_id in user_ids:
        if push_notice(db, user_id, "Update available", body, item_key=f"app-update:{version_code}"):
            sent += 1
    db.add(AppUpdatePush(version_code=version_code, version=version))
    db.flush()
    return sent


def tick_closed_app_notices(db: Session) -> None:
    """Credit today's Investor results and watch MetaAPI exits while phones are closed."""
    announce_app_update(db)
    _credit_investor_days(db)
    _credit_investment_days(db)
    _refresh_metaapi_books(db)


def keep_close_milestone(code: str) -> bool:
    return code in {"slhit", "tphit"}


def _credit_investor_days(db: Session) -> None:
    from app.models.entities import InvestorDesk, User
    from app.services.investor_desk_service import ensure_tables, reconcile_results

    ensure_tables(db)
    desks = db.scalars(select(InvestorDesk).where(InvestorDesk.consented_at.is_not(None))).all()
    for desk in desks:
        user = db.get(User, desk.user_id)
        if user is None or not user.is_active:
            continue
        reconcile_results(db, user, desk)


def _credit_investment_days(db: Session) -> None:
    from app.models.entities import User
    from app.services.asset_service import accrue_daily_investment_profit

    users = db.scalars(select(User).where(User.investment_project.is_(True), User.is_active.is_(True))).all()
    for user in users:
        accrue_daily_investment_profit(db, user)


def _refresh_metaapi_books(db: Session) -> None:
    from app.services.live_trades import refresh_open_trades, terminal_accounts

    accounts = [account for account in terminal_accounts(db) if account.connection_method in {"metaapi", "passprop"}]
    if accounts:
        refresh_open_trades(db, accounts)


def _account_users(db: Session, account_id) -> list:
    return list(db.scalars(select(AccountGrant.user_id).where(AccountGrant.account_id == account_id)).all())


def _reached(buy: bool, price: Decimal, level: Decimal | None, *, stop_side: bool) -> bool:
    if level is None:
        return False
    target = Decimal(level)
    if target <= 0:
        return False
    band = max(abs(price) * Decimal("0.0008"), Decimal("0.0000001"))
    if stop_side:
        return price <= target + band if buy else price >= target - band
    return price >= target - band if buy else price <= target + band


def _coin(currency: str) -> str:
    coin = (currency or "USDT").upper()
    if coin in {"USDTTRC20", "USDT"}:
        return "USDT"
    return coin


def _plain(value) -> str:
    text = format(Decimal(value or 0), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"
