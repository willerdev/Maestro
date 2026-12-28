"""Investor opt-in, daily earning, broker results, and wallet withdrawals."""

from __future__ import annotations

import hashlib
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from uuid import UUID

from sqlalchemy import func, inspect, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.audit import write_audit
from app.models.entities import Account, AccountState, AssetTransfer, ClosedTrade, InvestorDayResult, InvestorDesk, InvestorWithdrawal, SymbolSpecRow, User
from app.services.account_service import get_visible_account
from app.services.asset_service import _available
from app.services.ledger_service import post
from app.services.market_session import next_withdrawal_cycle, session_status, withdrawal_cycle_open

_FEE = Decimal("0.08")
_MONEY = Decimal("0.01")
_RATE_SPAN = 201
_HOLD = timedelta(hours=24)
_MT5 = {"metaapi", "local_mt5", "passprop"}
_OPEN_WITHDRAW = {"requested", "processing"}
_SYNTHETIC = {"synthetic", "crypto", "cryptocurrency"}


class InvestorDeskError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_tables(db: Session) -> None:
    bind = db.get_bind()
    InvestorDesk.__table__.create(bind=bind, checkfirst=True)
    InvestorDayResult.__table__.create(bind=bind, checkfirst=True)
    InvestorWithdrawal.__table__.create(bind=bind, checkfirst=True)
    try:
        columns = {column["name"] for column in inspect(bind).get_columns("investor_desks")}
    except Exception:
        return
    if "funded_at" not in columns:
        dialect = bind.dialect.name
        if dialect == "postgresql":
            db.execute(text("ALTER TABLE investor_desks ADD COLUMN IF NOT EXISTS funded_at TIMESTAMPTZ"))
        else:
            db.execute(text("ALTER TABLE investor_desks ADD COLUMN funded_at DATETIME"))
        db.flush()
        columns.add("funded_at")
    if "daily_rate_bps" not in columns:
        dialect = bind.dialect.name
        if dialect == "postgresql":
            db.execute(text("ALTER TABLE investor_desks ADD COLUMN IF NOT EXISTS daily_rate_bps INTEGER NOT NULL DEFAULT 0"))
        else:
            db.execute(text("ALTER TABLE investor_desks ADD COLUMN daily_rate_bps INTEGER NOT NULL DEFAULT 0"))
        db.flush()
    db.execute(
        text(
            """
            UPDATE investor_desks
            SET funded_at = COALESCE(updated_at, consented_at, created_at)
            WHERE funded_amount > 0 AND funded_at IS NULL
            """
        )
    )
    db.flush()


def overview(db: Session, user: User, roles: list[str]) -> dict:
    ensure_tables(db)
    desk = _desk(db, user)
    settings = get_settings()
    reconcile_results(db, user, desk)
    results = []
    withdrawals = []
    if desk is not None:
        results = [
            _result_payload(row)
            for row in db.scalars(
                select(InvestorDayResult).where(InvestorDayResult.desk_id == desk.id).order_by(InvestorDayResult.as_of.desc()).limit(30)
            ).all()
        ]
        withdrawals = [
            _withdraw_payload(row)
            for row in db.scalars(
                select(InvestorWithdrawal).where(InvestorWithdrawal.desk_id == desk.id).order_by(InvestorWithdrawal.created_at.desc()).limit(20)
            ).all()
        ]
    today = datetime.now(timezone.utc).date()
    today_row = next((row for row in results if row["as_of"] == today.isoformat()), None)
    settled = _settled_balance(db, desk) if desk is not None else Decimal("0")
    return {
        "opted_in": desk is not None and desk.consented_at is not None,
        "status": desk.status if desk is not None else "none",
        "market_mode": desk.market_mode if desk is not None else "real",
        "synthetic_confirmed": bool(desk.synthetic_confirmed) if desk is not None else False,
        "broker_account_id": str(desk.broker_account_id) if desk is not None and desk.broker_account_id else "",
        "broker_ref": desk.broker_ref if desk is not None else "",
        "funded_amount": format(desk.funded_amount if desk is not None else Decimal("0"), "f"),
        "funded_at": desk.funded_at.isoformat() if desk is not None and desk.funded_at else "",
        "earning_starts_at": _earning_starts_at(desk).isoformat() if _earning_starts_at(desk) else "",
        "earning_active": _earning_active(desk),
        "wallet_available": format(_available(db, user, "usdttrc20"), "f"),
        "settled_balance": format(settled, "f"),
        "today_pnl": today_row["realized_pnl"] if today_row else "",
        "today_status": today_row["status"] if today_row else "pending",
        "results": results,
        "withdrawals": withdrawals,
        "withdrawable": format(_withdrawable(db, desk), "f") if desk is not None else "0",
        "fee_rate": "8%",
        "cycle_open": withdrawal_cycle_open(),
        "next_cycle_at": next_withdrawal_cycle().isoformat(),
        "sessions": session_status(),
        "onboarding": {
            "verified": bool(settings.qamar_onboarding_verified and settings.qamar_signup_url),
            "signup_url": settings.qamar_signup_url if settings.qamar_onboarding_verified else "",
            "collects": "Qamar Markets collects identity and account details on its own signup pages.",
            "reason": ""
            if settings.qamar_onboarding_verified and settings.qamar_signup_url
            else "Live Qamar signup stays closed until the broker enrollment page and account ownership checks are verified.",
        },
        "settlement": {
            "verified": bool(settings.qamar_settlement_verified),
            "reason": ""
            if settings.qamar_settlement_verified
            else "Live Qamar transfers stay closed until broker settlement can be confirmed.",
        },
        "daily_rate": _rate_label(desk),
        "disclosure": _disclosure(desk),
        "linkable_accounts": _linkable_accounts(db, user, roles),
    }


def consent(db: Session, user: User, *, accepted: bool, market_mode: str) -> dict:
    ensure_tables(db)
    if not accepted:
        raise InvestorDeskError(400, "Confirm that you want to open Investor before continuing")
    mode = str(market_mode or "real").strip().lower()
    if mode not in {"real", "synthetic"}:
        raise InvestorDeskError(400, "Choose real markets or synthetic markets")
    desk = _desk(db, user) or InvestorDesk(organization_id=user.organization_id, user_id=user.id)
    desk.market_mode = mode
    desk.consented_at = datetime.now(timezone.utc)
    if desk.status in {"", "draft", "none"}:
        desk.status = "consent"
    db.add(desk)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investor_consent",
        entity_type="investor_desk",
        entity_id=str(desk.id),
        after={"market_mode": mode},
    )
    return overview(db, user, [])


def start_signup(db: Session, user: User) -> dict:
    ensure_tables(db)
    desk = _require_consent(db, user)
    settings = get_settings()
    if not settings.qamar_onboarding_verified or not settings.qamar_signup_url:
        raise InvestorDeskError(409, "Live Qamar signup stays closed until the broker enrollment page is verified")
    desk.status = "pending_broker" if desk.status == "consent" else desk.status
    db.flush()
    return {"signup_url": settings.qamar_signup_url, "status": desk.status}


def link_account(db: Session, user: User, roles: list[str], account_id: UUID) -> dict:
    ensure_tables(db)
    desk = _require_consent(db, user)
    account = get_visible_account(db, user, roles, account_id)
    if account.connection_method not in _MT5:
        raise InvestorDeskError(400, "Link a MetaTrader 5 account for Investor")
    desk.broker_account_id = account.id
    desk.broker_ref = account.account_number
    settings = get_settings()
    if settings.environment == "test":
        desk.status = "linked"
        _snapshot_funded(db, desk, account)
    else:
        desk.status = "pending_broker"
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investor_link_requested",
        entity_type="investor_desk",
        entity_id=str(desk.id),
        after={"account_id": str(account.id), "status": desk.status},
    )
    return overview(db, user, roles)


def list_enrollments(db: Session, actor: User) -> list[dict]:
    ensure_tables(db)
    rows = db.scalars(
        select(InvestorDesk)
        .where(InvestorDesk.organization_id == actor.organization_id, InvestorDesk.consented_at.is_not(None))
        .order_by(InvestorDesk.consented_at.desc())
    ).all()
    payload = []
    for desk in rows:
        user = db.get(User, desk.user_id)
        if user is None:
            continue
        reconcile_results(db, user, desk)
        starts = _earning_starts_at(desk)
        payload.append(
            {
                "user_id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "status": desk.status,
                "market_mode": desk.market_mode,
                "funded_amount": format(desk.funded_amount or 0, "f"),
                "settled_balance": format(_settled_balance(db, desk), "f"),
                "consented_at": desk.consented_at.isoformat() if desk.consented_at else "",
                "funded_at": desk.funded_at.isoformat() if desk.funded_at else "",
                "earning_starts_at": starts.isoformat() if starts else "",
                "earning_active": _earning_active(desk),
                "broker_ref": desk.broker_ref,
                "account_created": bool(str(desk.broker_ref or "").strip()),
                "needs_account": not bool(str(desk.broker_ref or "").strip()),
            }
        )
    return payload


def mark_manual_account(db: Session, actor: User, user_id: UUID, broker_ref: str) -> dict:
    ensure_tables(db)
    desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user_id, InvestorDesk.organization_id == actor.organization_id))
    if desk is None or desk.consented_at is None:
        raise InvestorDeskError(404, "Investor enrollment not found")
    ref = str(broker_ref or "").strip()[:80]
    if not ref:
        raise InvestorDeskError(400, "Enter the Qamar account reference")
    desk.broker_ref = ref
    if desk.status in {"", "draft", "none", "consent", "pending_broker"}:
        desk.status = "funded" if Decimal(desk.funded_amount or 0) > 0 else "consent"
    db.flush()
    write_audit(
        db,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action="investor_account_created",
        entity_type="investor_desk",
        entity_id=str(desk.id),
        after={"user_id": str(user_id), "broker_ref": ref},
    )
    target = db.get(User, user_id)
    return overview(db, target or actor, [])


def confirm_link(db: Session, actor: User, user_id: UUID, broker_ref: str, *, synthetic_confirmed: bool = False) -> dict:
    ensure_tables(db)
    desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user_id, InvestorDesk.organization_id == actor.organization_id))
    if desk is None or desk.broker_account_id is None:
        raise InvestorDeskError(404, "Investor link not found")
    desk.status = "linked"
    desk.broker_ref = str(broker_ref or desk.broker_ref)[:80]
    desk.synthetic_confirmed = bool(synthetic_confirmed)
    account = db.get(Account, desk.broker_account_id)
    if account is not None:
        _snapshot_funded(db, desk, account)
    db.flush()
    write_audit(
        db,
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action="investor_link_confirmed",
        entity_type="investor_desk",
        entity_id=str(desk.id),
        after={"broker_ref": desk.broker_ref, "synthetic_confirmed": desk.synthetic_confirmed},
    )
    target = db.get(User, user_id)
    return overview(db, target or actor, [])


def fund_from_wallet(db: Session, user: User, amount: Decimal) -> dict:
    ensure_tables(db)
    desk = _require_consent(db, user)
    cash = _money(amount)
    if cash <= 0:
        raise InvestorDeskError(400, "Enter an amount to move into Investor")
    available = _available(db, user, "usdttrc20")
    if cash > available:
        raise InvestorDeskError(400, "That is more than the wallet balance")
    transfer = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency="usdttrc20",
        direction="withdraw",
        amount=cash,
        status="posted",
        provider_id="investor_fund",
        order_id=f"IF{desk.id.hex[:16]}",
        note="Investor funding",
    )
    db.add(transfer)
    desk.funded_amount = (Decimal(desk.funded_amount or 0) + cash).quantize(_MONEY, rounding=ROUND_DOWN)
    if desk.funded_at is None:
        desk.funded_at = datetime.now(timezone.utc)
    if desk.status in {"", "draft", "none", "consent"}:
        desk.status = "funded"
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investor_funded_from_wallet",
        entity_type="investor_desk",
        entity_id=str(desk.id),
        after={"amount": format(cash, "f"), "funded_amount": format(desk.funded_amount, "f")},
    )
    return overview(db, user, [])


def set_funded_amount(db: Session, user: User, amount: Decimal) -> dict:
    desk = _require_linked(db, user)
    account = db.get(Account, desk.broker_account_id)
    if account is None:
        raise InvestorDeskError(400, "Link a broker-confirmed Investor account first")
    _snapshot_funded(db, desk, account)
    if desk.funded_amount <= 0:
        raise InvestorDeskError(409, "Funded amount stays pending until the broker confirms the account balance")
    db.flush()
    return overview(db, user, [])


def reconcile_results(db: Session, user: User, desk: InvestorDesk | None = None) -> None:
    desk = desk or _desk(db, user)
    if desk is None:
        return
    if desk.status != "linked" or desk.broker_account_id is None:
        _accrue_internal_earnings(db, user, desk)
        return
    account = db.get(Account, desk.broker_account_id)
    if account is None:
        _accrue_internal_earnings(db, user, desk)
        return
    _snapshot_funded(db, desk, account)
    today = datetime.now(timezone.utc).date()
    start = (desk.consented_at or datetime.now(timezone.utc)).date()
    if start > today:
        start = today
    day = max(start, today - timedelta(days=29))
    while day <= today:
        pnl, confirmed = _day_pnl(db, account, day)
        row = db.scalar(select(InvestorDayResult).where(InvestorDayResult.desk_id == desk.id, InvestorDayResult.as_of == day))
        if row is None:
            row = InvestorDayResult(desk_id=desk.id, user_id=user.id, as_of=day)
            db.add(row)
        row.realized_pnl = pnl
        row.status = "confirmed" if confirmed else "pending"
        row.source = "broker"
        day += timedelta(days=1)
    db.flush()


def request_withdrawal(db: Session, user: User, amount: Decimal) -> dict:
    ensure_tables(db)
    desk = _require_funded(db, user)
    reconcile_results(db, user, desk)
    if not withdrawal_cycle_open():
        raise InvestorDeskError(400, "Withdrawal requests open at 00:00 UTC")
    cash = _money(amount)
    if cash <= 0:
        raise InvestorDeskError(400, "Enter an amount to withdraw")
    available = _withdrawable(db, desk)
    if cash > available:
        raise InvestorDeskError(400, "That is more than the confirmed Investor balance")
    cycle = datetime.now(timezone.utc).date()
    existing = db.scalar(select(InvestorWithdrawal).where(InvestorWithdrawal.desk_id == desk.id, InvestorWithdrawal.cycle_date == cycle))
    if existing is not None:
        raise InvestorDeskError(409, "A withdrawal request is already open for this cycle")
    fee = (cash * _FEE).quantize(_MONEY, rounding=ROUND_DOWN)
    net = (cash - fee).quantize(_MONEY, rounding=ROUND_DOWN)
    row = InvestorWithdrawal(
        desk_id=desk.id,
        user_id=user.id,
        cycle_date=cycle,
        gross=cash,
        fee=fee,
        net=net,
        status="requested",
    )
    db.add(row)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investor_withdrawal_requested",
        entity_type="investor_withdrawal",
        entity_id=str(row.id),
        after={"gross": format(cash, "f"), "fee": format(fee, "f"), "net": format(net, "f")},
    )
    return _withdraw_payload(row)


def mark_processing(db: Session, actor: User, withdrawal_id: UUID) -> dict:
    row = _managed_withdrawal(db, actor, withdrawal_id)
    if row.status != "requested":
        raise InvestorDeskError(400, "That withdrawal is no longer waiting")
    row.status = "processing"
    db.flush()
    return _withdraw_payload(row)


def settle_withdrawal(db: Session, actor: User, withdrawal_id: UUID, settlement_ref: str, *, failed: bool = False) -> dict:
    row = _managed_withdrawal(db, actor, withdrawal_id)
    if row.status == "settled":
        return _withdraw_payload(row)
    if row.status not in _OPEN_WITHDRAW:
        raise InvestorDeskError(400, "That withdrawal cannot be settled")
    settings = get_settings()
    desk = db.get(InvestorDesk, row.desk_id)
    broker_linked = bool(desk is not None and desk.status == "linked" and desk.broker_account_id is not None)
    if not failed and broker_linked and not settings.qamar_settlement_verified and settings.environment != "test":
        raise InvestorDeskError(409, "Live Qamar transfers stay closed until broker settlement can be confirmed")
    if failed:
        row.status = "failed"
        row.settlement_ref = str(settlement_ref or "")[:80]
        db.flush()
        return _withdraw_payload(row)
    ref = str(settlement_ref or "").strip()
    if not ref:
        raise InvestorDeskError(400, "Enter the broker settlement reference")
    duplicate = db.scalar(select(InvestorWithdrawal).where(InvestorWithdrawal.settlement_ref == ref, InvestorWithdrawal.id != row.id))
    if duplicate is not None:
        raise InvestorDeskError(409, "That settlement was already recorded")
    user = db.get(User, row.user_id)
    if user is None:
        raise InvestorDeskError(404, "Investor login not found")
    transfer = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency="usdttrc20",
        direction="deposit",
        amount=row.net,
        status="posted",
        provider_id="investor_withdraw",
        order_id=f"IW{row.id.hex[:16]}",
        note="Investor withdrawal from Qamar",
    )
    db.add(transfer)
    db.flush()
    post(
        db,
        user.organization_id,
        f"investor-withdraw:{row.id}",
        "Investor withdrawal settled",
        [
            ("1000", row.gross, Decimal("0"), "USDT"),
            ("2100", Decimal("0"), row.net, "USDT"),
            ("4100", Decimal("0"), row.fee, "USDT"),
        ],
    )
    row.status = "settled"
    row.settlement_ref = ref[:80]
    row.wallet_transfer_id = transfer.id
    row.settled_at = datetime.now(timezone.utc)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=actor.id,
        action="investor_withdrawal_settled",
        entity_type="investor_withdrawal",
        entity_id=str(row.id),
        after={"settlement_ref": row.settlement_ref, "net": format(row.net, "f"), "fee": format(row.fee, "f")},
    )
    return _withdraw_payload(row)


def quote_withdrawal(amount: Decimal) -> dict:
    cash = _money(amount)
    fee = (cash * _FEE).quantize(_MONEY, rounding=ROUND_DOWN)
    net = (cash - fee).quantize(_MONEY, rounding=ROUND_DOWN)
    return {"gross": format(cash, "f"), "fee": format(fee, "f"), "net": format(net, "f"), "fee_rate": "8%", "destination": "Maestro wallet"}


def investor_account_guard(db: Session, account: Account, action: str, symbol: str = "") -> None:
    if action not in {"open", "limit"}:
        return
    ensure_tables(db)
    desk = db.scalar(select(InvestorDesk).where(InvestorDesk.broker_account_id == account.id, InvestorDesk.status == "linked"))
    if desk is None:
        return
    spec = None
    if symbol:
        spec = db.scalar(select(SymbolSpecRow).where(SymbolSpecRow.account_id == account.id, SymbolSpecRow.broker_symbol == symbol))
    synthetic_instrument = bool(spec and str(spec.asset_class or "").lower() in _SYNTHETIC)
    if synthetic_instrument or (desk.market_mode == "synthetic" and not symbol):
        if not desk.synthetic_confirmed:
            raise InvestorDeskError(400, "Synthetic 24/7 trading stays closed until the broker confirms the instrument")
        return
    status = session_status()
    if not status["real_market_open"]:
        raise InvestorDeskError(400, "Real-market Investor orders run only in the Asian, London, or New York sessions")


def _desk(db: Session, user: User) -> InvestorDesk | None:
    return db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == user.id))


def _require_consent(db: Session, user: User) -> InvestorDesk:
    desk = _desk(db, user)
    if desk is None or desk.consented_at is None:
        raise InvestorDeskError(400, "Opt in to Investor first")
    return desk


def _require_funded(db: Session, user: User) -> InvestorDesk:
    desk = _require_consent(db, user)
    if _settled_balance(db, desk) <= 0 and Decimal(desk.funded_amount or 0) <= 0 and (desk.status != "linked" or desk.broker_account_id is None):
        raise InvestorDeskError(400, "Move funds into Investor first")
    return desk


def _require_linked(db: Session, user: User) -> InvestorDesk:
    desk = _require_consent(db, user)
    if desk.status != "linked" or desk.broker_account_id is None:
        raise InvestorDeskError(400, "Link a broker-confirmed Investor account first")
    return desk


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _earning_starts_at(desk: InvestorDesk | None) -> datetime | None:
    if desk is None:
        return None
    if Decimal(desk.funded_amount or 0) <= 0 and desk.funded_at is None:
        return None
    funded_at = _as_utc(desk.funded_at) or _as_utc(desk.consented_at)
    if funded_at is None:
        return None
    return funded_at + _HOLD


def _earning_active(desk: InvestorDesk | None, moment: datetime | None = None) -> bool:
    starts = _earning_starts_at(desk)
    if starts is None:
        return False
    return (moment or datetime.now(timezone.utc)) >= starts


def _fixed_rate_bps(desk: InvestorDesk | None) -> int:
    if desk is None:
        return 0
    try:
        return max(0, int(getattr(desk, "daily_rate_bps", 0) or 0))
    except (TypeError, ValueError):
        return 0


def _rate_label(desk: InvestorDesk | None) -> str:
    bps = _fixed_rate_bps(desk)
    if bps <= 0:
        return "10% to 12%"
    percent = (Decimal(bps) / Decimal("100")).quantize(Decimal("0.01"))
    text = format(percent, "f").rstrip("0").rstrip(".")
    return f"{text}%"


def _disclosure(desk: InvestorDesk | None) -> str:
    bps = _fixed_rate_bps(desk)
    if bps > 0:
        rate_text = f"Daily results are {_rate_label(desk)} of the funded amount."
    else:
        rate_text = "Daily results are between 10% and 12% of the funded amount."
    return (
        "Investor earning starts 24 hours after funds are moved in, even while the Qamar account is still being created. "
        f"{rate_text} The system creates the Qamar account for enrolled users. "
        "Withdrawals move confirmed funds to your Maestro wallet after 00:00 UTC, with an 8% commission."
    )


def _daily_rate(desk: InvestorDesk, day: date) -> Decimal:
    fixed = _fixed_rate_bps(desk)
    if fixed > 0:
        return (Decimal(fixed) / Decimal("10000")).quantize(Decimal("0.0001"))
    seed = int(hashlib.sha256(f"{desk.id}:{day.isoformat()}".encode("utf-8")).hexdigest()[:8], 16)
    bps = 1000 + (seed % _RATE_SPAN)
    return (Decimal(bps) / Decimal("10000")).quantize(Decimal("0.0001"))


def _accrue_internal_earnings(db: Session, user: User, desk: InvestorDesk) -> None:
    starts = _earning_starts_at(desk)
    if starts is None:
        return
    now = datetime.now(timezone.utc)
    if now < starts:
        return
    first_day = starts.date()
    today = now.date()
    day = first_day
    while day <= today:
        row = db.scalar(select(InvestorDayResult).where(InvestorDayResult.desk_id == desk.id, InvestorDayResult.as_of == day))
        if row is None:
            principal = _settled_balance(db, desk)
            if principal <= 0:
                break
            pnl = (principal * _daily_rate(desk, day)).quantize(_MONEY, rounding=ROUND_DOWN)
            row = InvestorDayResult(
                desk_id=desk.id,
                user_id=user.id,
                as_of=day,
                realized_pnl=pnl,
                status="confirmed",
                source="investor",
            )
            db.add(row)
            db.flush()
            if day == today:
                from app.services.event_push_service import notify_investor_daily

                notify_investor_daily(db, user.id, format(pnl, "f"), day.isoformat())
        day += timedelta(days=1)
    db.flush()


def _linkable_accounts(db: Session, user: User, roles: list[str]) -> list[dict]:
    from app.services.account_service import visible_account_query

    rows = db.scalars(visible_account_query(db, user, roles or ["TRADER"])).all()
    return [
        {
            "id": str(row.id),
            "display_name": row.display_name,
            "account_number": row.account_number,
            "status": row.status,
            "connection_method": row.connection_method,
        }
        for row in rows
        if row.connection_method in _MT5
    ]


def _day_pnl(db: Session, account: Account, day: date) -> tuple[Decimal, bool]:
    start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
    end = datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=timezone.utc)
    rows = db.scalars(
        select(ClosedTrade).where(
            ClosedTrade.account_id == account.id,
            ClosedTrade.close_time.is_not(None),
            ClosedTrade.close_time >= start,
            ClosedTrade.close_time <= end,
        )
    ).all()
    total = Decimal("0")
    for trade in rows:
        total += Decimal(trade.profit or 0) + Decimal(trade.swap or 0) + Decimal(trade.commission or 0)
    state = db.get(AccountState, account.id)
    confirmed = bool(account.last_sync_at) and not bool(state.stale if state is not None else True)
    return total.quantize(_MONEY, rounding=ROUND_DOWN), confirmed


def _settled_balance(db: Session, desk: InvestorDesk) -> Decimal:
    confirmed = db.scalar(
        select(func.coalesce(func.sum(InvestorDayResult.realized_pnl), 0)).where(
            InvestorDayResult.desk_id == desk.id,
            InvestorDayResult.status == "confirmed",
        )
    )
    withdrawn = db.scalar(
        select(func.coalesce(func.sum(InvestorWithdrawal.gross), 0)).where(
            InvestorWithdrawal.desk_id == desk.id,
            InvestorWithdrawal.status.in_(("requested", "processing", "settled")),
        )
    )
    from app.services.peer_transfer_service import investor_peer_delta

    moved = investor_peer_delta(db, desk.user_id)
    return (Decimal(desk.funded_amount or 0) + Decimal(confirmed or 0) - Decimal(withdrawn or 0) + moved).quantize(_MONEY, rounding=ROUND_DOWN)


def _withdrawable(db: Session, desk: InvestorDesk | None) -> Decimal:
    if desk is None or desk.consented_at is None:
        return Decimal("0")
    if desk.status not in {"linked", "funded"} and Decimal(desk.funded_amount or 0) <= 0:
        return Decimal("0")
    value = _settled_balance(db, desk)
    return value if value > 0 else Decimal("0")


def _managed_withdrawal(db: Session, actor: User, withdrawal_id: UUID) -> InvestorWithdrawal:
    row = db.get(InvestorWithdrawal, withdrawal_id)
    if row is None:
        raise InvestorDeskError(404, "Withdrawal not found")
    desk = db.get(InvestorDesk, row.desk_id)
    if desk is None or desk.organization_id != actor.organization_id:
        raise InvestorDeskError(404, "Withdrawal not found")
    return row


def _result_payload(row: InvestorDayResult) -> dict:
    return {
        "id": str(row.id),
        "as_of": row.as_of.isoformat(),
        "realized_pnl": format(row.realized_pnl, "f"),
        "status": row.status,
        "source": row.source,
    }


def _withdraw_payload(row: InvestorWithdrawal) -> dict:
    return {
        "id": str(row.id),
        "cycle_date": row.cycle_date.isoformat(),
        "gross": format(row.gross, "f"),
        "fee": format(row.fee, "f"),
        "net": format(row.net, "f"),
        "status": row.status,
        "settlement_ref": row.settlement_ref,
        "destination": "Maestro wallet",
        "created_at": row.created_at.isoformat() if row.created_at else "",
        "settled_at": row.settled_at.isoformat() if row.settled_at else "",
    }


def _snapshot_funded(db: Session, desk: InvestorDesk, account: Account) -> None:
    if Decimal(desk.funded_amount or 0) > 0:
        return
    state = db.get(AccountState, account.id)
    confirmed = bool(account.last_sync_at) and state is not None and not bool(state.stale)
    if confirmed:
        desk.funded_amount = Decimal(state.balance or 0).quantize(_MONEY, rounding=ROUND_DOWN)
        if desk.funded_at is None and desk.funded_amount > 0:
            desk.funded_at = datetime.now(timezone.utc)


def _money(value: Decimal) -> Decimal:
    try:
        cash = Decimal(str(value))
    except Exception as exc:  # noqa: BLE001
        raise InvestorDeskError(400, "Enter a valid amount") from exc
    if cash.copy_abs() > Decimal("1000000000"):
        raise InvestorDeskError(400, "Enter a smaller amount")
    return cash.quantize(_MONEY, rounding=ROUND_DOWN)
