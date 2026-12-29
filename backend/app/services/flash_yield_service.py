"""Flash Yield: USDT crypto-options style rise/fall that doubles capital in 28 hours."""

from __future__ import annotations

import math
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain.audit import write_audit
from app.models.entities import AssetTransfer, FlashYieldPosition, FlashYieldTransaction, User
from app.services.asset_service import _available

DURATION = timedelta(hours=28)
DURATION_HOURS = int(DURATION.total_seconds() // 3600)
MIN_DEPOSIT = Decimal("100")
VIEW_WALLET_MIN = Decimal("700")
STOP_WAIT_MIN = 20
STOP_WAIT_MAX = 36
PROGRESS_WHATSAPP_EVERY = timedelta(hours=1)
# Soft pullback for the live path, then resume toward 2× by the extended ends_at.
SOFT_RESET_AT = datetime(2026, 12, 10, 12, 21, tzinfo=timezone.utc)
SOFT_RESET_VALUE = Decimal("1090")
SOFT_RESET_PRINCIPAL = Decimal("730")
SOFT_RESET_REMAINING = timedelta(hours=9)
# After soft reset: first analysis pause starts randomly within 1h, then 2h run / 1h pause.
ANALYSIS_RUN = timedelta(hours=2)
ANALYSIS_PAUSE = timedelta(hours=1)
ANALYSIS_MESSAGE = "Analysis in progress — verifying signals to ensure the next moves"
# Weekend hold: Sat 01:00 → Mon 01:00 Africa/Kampala (matches typical Fri evening → Sun evening close/open).
DESK_TZ = ZoneInfo("Africa/Kampala")
WEEKEND_HOLD_START_HOUR = 1
WEEKEND_HOLD_HOURS = 48
WEEKEND_MESSAGE = "Weekend hold — path is paused while systems stabilize; activity resumes Monday"
WEEKEND_RESUME_MESSAGE = "Weekend hold ended — path is active again and continuing toward target"
HOLD_MESSAGE = "Bank holiday hold — path is paused; value is held and the clock resumes when this hold ends"
HOLD_LOCK_MESSAGE = "Stop and withdraw stay locked while Flash Yield is on bank holiday hold"
_SCALE = Decimal("0.00000001")
_TICK_FLOOR = Decimal("0.01")
PRODUCT_NAME = "Flash Yield"
PRODUCT_TAGLINE = "Crypto Options · Rise & Fall"
_ACTIVE = ("open", "stopping")

TECH_TERMS = (
    "Implied volatility spike",
    "Option delta drift",
    "Block confirmation lag",
    "Mempool congestion",
    "Gas oracle refresh",
    "Hash-rate pulse",
    "Liquidity depth shift",
    "Funding rate flip",
    "Basis convergence",
    "Order-book imbalance",
    "Latency arb window",
    "Settlement epoch tick",
    "Oracle heartbeat",
    "Cross-venue spread",
    "Risk engine reprice",
)


class FlashYieldError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


_SCHEMA_READY = False


def ensure_table(db: Session) -> None:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return
    from sqlalchemy import text

    FlashYieldPosition.__table__.create(bind=db.get_bind(), checkfirst=True)
    FlashYieldTransaction.__table__.create(bind=db.get_bind(), checkfirst=True)
    try:
        db.execute(text("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS last_roi_notified INTEGER NOT NULL DEFAULT 0"))
        db.execute(text("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS last_marked_value NUMERIC(18, 8) NOT NULL DEFAULT 0"))
        db.execute(text("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS stopping_until TIMESTAMPTZ"))
        db.execute(text("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS paused_from TIMESTAMPTZ"))
        db.execute(text("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS paused_until TIMESTAMPTZ"))
        db.execute(text("ALTER TABLE flash_yield_positions ADD COLUMN IF NOT EXISTS last_progress_at TIMESTAMPTZ"))
        db.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS flash_yield_view BOOLEAN NOT NULL DEFAULT FALSE"))
        db.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS flash_yield_trade BOOLEAN NOT NULL DEFAULT FALSE"))
        db.flush()
        _SCHEMA_READY = True
    except Exception:
        pass


def access_for(db: Session, user: User, roles: list[str] | None = None) -> dict:
    """Who may see Flash Yield, and who may deposit/stop."""
    from app.domain.rbac import allows

    ensure_table(db)
    roles = list(roles or [])
    wallet = _wallet_usdt(db, user)
    view_grant = bool(getattr(user, "flash_yield_view", False))
    trade_grant = bool(getattr(user, "flash_yield_trade", False))
    funded = wallet >= VIEW_WALLET_MIN
    owns_active = (
        db.scalar(
            select(FlashYieldPosition.id).where(
                FlashYieldPosition.user_id == user.id,
                FlashYieldPosition.status.in_(_ACTIVE),
            )
        )
        is not None
    )
    admin = allows(roles, "users.manage") or allows(roles, "*")
    can_write = allows(roles, "accounts.write")
    visible = bool(admin or view_grant or trade_grant or funded or owns_active)
    # View grant alone is read-only. Trade grant, wallet unlock, ownership, or admin may trade.
    can_trade = bool(can_write and (admin or trade_grant or funded or owns_active))
    reason = ""
    if not visible:
        reason = f"Flash Yield unlocks at {format(VIEW_WALLET_MIN, 'f')} USDT in wallet, or when an admin grants access."
    elif not can_trade:
        reason = "View access: you can follow live progress. Stop and deposits stay with the path owner."
    return {
        "visible": visible,
        "can_trade": can_trade,
        "can_share": bool(admin),
        "view_grant": view_grant,
        "trade_grant": trade_grant,
        "wallet_unlock": funded,
        "wallet_usdt": format(wallet, "f"),
        "view_wallet_min": format(VIEW_WALLET_MIN, "f"),
        "owns_active": owns_active,
        "reason": reason,
    }


def desk(db: Session, user: User, roles: list[str] | None = None) -> dict:
    ensure_table(db)
    _sync_soft_reset_schedule(db)
    access = access_for(db, user, roles)
    if not access["visible"]:
        return {
            "product": PRODUCT_NAME,
            "tagline": PRODUCT_TAGLINE,
            "visible": False,
            "can_trade": False,
            "access": access,
            "duration_hours": DURATION_HOURS,
            "target_multiplier": "2.00",
            "min_deposit": format(MIN_DEPOSIT, "f"),
            "wallet_usdt": access["wallet_usdt"],
            "wallet_currency": "usdttrc20",
            "early_exit_rule": "Stop returns principal plus half of current profit after a short unwind wait",
            "stop_wait_min_minutes": STOP_WAIT_MIN,
            "stop_wait_max_minutes": STOP_WAIT_MAX,
            "view_wallet_min": format(VIEW_WALLET_MIN, "f"),
            "positions": [],
            "active": None,
            "transactions": [],
        }
    # Read-only desk: ticks, stop settlement, and WhatsApp run in the background loop.
    # Polling this endpoint every few seconds must not call external WhatsApp or block on writes.
    own = list(
        db.scalars(
            select(FlashYieldPosition)
            .where(
                FlashYieldPosition.organization_id == user.organization_id,
                FlashYieldPosition.user_id == user.id,
            )
            .order_by(FlashYieldPosition.created_at.desc())
            .limit(40)
        ).all()
    )
    # Viewers / full-access grantees / admins also see live org paths.
    shared: list[FlashYieldPosition] = []
    if access["view_grant"] or access["trade_grant"] or _is_admin(roles or []):
        shared = list(
            db.scalars(
                select(FlashYieldPosition)
                .where(
                    FlashYieldPosition.organization_id == user.organization_id,
                    FlashYieldPosition.status.in_(_ACTIVE),
                    FlashYieldPosition.user_id != user.id,
                )
                .order_by(FlashYieldPosition.created_at.desc())
                .limit(20)
            ).all()
        )
    rows = own + shared
    own_active = next((row for row in own if row.status in _ACTIVE), None)
    shared_active = next((row for row in shared if row.status in _ACTIVE), None)
    active_row = own_active or shared_active
    share_control = bool(access["trade_grant"] or _is_admin(roles or []))
    active_view = (
        _view(active_row, viewer_id=user.id, can_trade=access["can_trade"], share_control=share_control)
        if active_row
        else None
    )
    wallet = access.get("wallet_usdt") or format(_wallet_usdt(db, user), "f")
    return {
        "product": PRODUCT_NAME,
        "tagline": PRODUCT_TAGLINE,
        "visible": True,
        "can_trade": access["can_trade"],
        "access": access,
        "duration_hours": _duration_hours(active_row),
        "target_multiplier": "2.00",
        "min_deposit": format(MIN_DEPOSIT, "f"),
        "wallet_usdt": wallet,
        "wallet_currency": "usdttrc20",
        "early_exit_rule": "Stop returns principal plus half of current profit after a short unwind wait",
        "stop_wait_min_minutes": STOP_WAIT_MIN,
        "stop_wait_max_minutes": STOP_WAIT_MAX,
        "view_wallet_min": format(VIEW_WALLET_MIN, "f"),
        "positions": [
            _view(row, viewer_id=user.id, can_trade=access["can_trade"], share_control=share_control) for row in rows
        ],
        "active": active_view,
        "transactions": _transactions(
            db,
            user,
            include_org_active=bool(access["view_grant"] or access["trade_grant"] or _is_admin(roles or [])),
        ),
    }


def _duration_hours(row: FlashYieldPosition | None) -> float | int:
    """Hours for the live path, or the default open duration when none is active."""
    if row is None or row.started_at is None or row.ends_at is None:
        return DURATION_HOURS
    started = row.started_at if row.started_at.tzinfo else row.started_at.replace(tzinfo=timezone.utc)
    ends = _path_ends(row)
    hours = max((ends - started).total_seconds(), 0.0) / 3600.0
    whole = round(hours)
    return whole if abs(hours - whole) < 1e-6 else round(hours, 2)


def _is_admin(roles: list[str]) -> bool:
    from app.domain.rbac import allows

    return allows(roles, "users.manage") or allows(roles, "*")


def list_share_targets(db: Session, user: User, roles: list[str] | None = None) -> list[dict]:
    """Org members an admin can grant Flash Yield view to (read-only progress share)."""
    ensure_table(db)
    if not _is_admin(roles or []):
        raise FlashYieldError(403, "Only admins can share Flash Yield progress")
    query = (
        select(User)
        .where(User.organization_id == user.organization_id, User.id != user.id, User.is_active.is_(True))
        .order_by(User.email.asc())
    )
    rows = list(db.scalars(query).all())
    return [
        {
            "id": str(row.id),
            "email": row.email,
            "full_name": row.full_name,
            "flash_yield_view": bool(getattr(row, "flash_yield_view", False)),
            "flash_yield_trade": bool(getattr(row, "flash_yield_trade", False)),
        }
        for row in rows
    ]


def open_position(db: Session, user: User, amount: Decimal | str, ip: str = "", roles: list[str] | None = None) -> dict:
    ensure_table(db)
    access = access_for(db, user, roles)
    if not access["can_trade"]:
        raise FlashYieldError(403, access["reason"] or "Flash Yield trading is not available on this account")
    try:
        cash = Decimal(amount).quantize(_SCALE, rounding=ROUND_DOWN)
    except Exception as exc:
        raise FlashYieldError(400, "Enter an amount in USDT") from exc
    if cash < MIN_DEPOSIT:
        raise FlashYieldError(400, f"Minimum wallet transfer is {format(MIN_DEPOSIT, 'f')} USDT")
    if _wallet_usdt(db, user) < cash:
        raise FlashYieldError(400, "Not enough USDT in the wallet")
    open_row = db.scalar(
        select(FlashYieldPosition).where(
            FlashYieldPosition.user_id == user.id,
            FlashYieldPosition.status.in_(_ACTIVE),
        )
    )
    if open_row is not None:
        raise FlashYieldError(409, "Close or finish your open Flash Yield position first")
    coin = "usdttrc20" if _available(db, user, "usdttrc20") >= cash else "usdt"
    if _available(db, user, coin) < cash:
        raise FlashYieldError(400, "Not enough USDT in the wallet")
    now = datetime.now(timezone.utc)
    ref = f"FY{uuid4().hex[:16]}"
    transfer = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency=coin,
        direction="flash_yield",
        amount=cash,
        status="hold",
        note="Flash Yield wallet transfer",
        order_id=ref,
    )
    db.add(transfer)
    db.flush()
    seed = abs(hash(str(transfer.id))) % (2**31)
    row = FlashYieldPosition(
        id=uuid4(),
        organization_id=user.organization_id,
        user_id=user.id,
        transfer_id=transfer.id,
        principal=cash,
        currency=coin,
        curve_seed=seed,
        status="open",
        started_at=now,
        ends_at=now + DURATION,
        last_roi_notified=0,
        last_marked_value=cash,
        last_progress_at=now,
        note="Wallet transfer into Flash Yield path toward 2×",
    )
    db.add(row)
    db.flush()
    deposit_tx = _add_tx(
        db,
        row,
        kind="deposit",
        amount=cash,
        balance_after=cash,
        label="Deposit from wallet",
    )
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="flash_yield_opened",
        entity_type="flash_yield",
        entity_id=str(row.id),
        after={"principal": format(cash, "f"), "ends_at": row.ends_at.isoformat()},
        ip_address=ip,
    )
    _notify(db, user.id, f"Flash Yield: transferred {format(cash, 'f')} USDT from wallet. Path targets 2× in {DURATION_HOURS} hours.")
    from app.services.whatsapp_service import format_money_tx_message, notify_flash_yield_whatsapp

    wa_ok = notify_flash_yield_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Flash Yield deposit",
            email=user.email,
            amount=format(cash, "f"),
            status="open",
            tx_id=str(deposit_tx.id),
            tx_hash=deposit_tx.tx_hash,
            note=f"Ends {row.ends_at.isoformat()}",
        ),
        idempotency_key=f"fy-deposit-{row.id}",
    )
    if not wa_ok:
        # One retry without idempotency so a transient Reawap blip still reaches admin.
        notify_flash_yield_whatsapp(
            db,
            user.organization_id,
            format_money_tx_message(
                title="Flash Yield deposit",
                email=user.email,
                amount=format(cash, "f"),
                status="open",
                tx_id=str(deposit_tx.id),
                tx_hash=deposit_tx.tx_hash,
                note=f"Ends {row.ends_at.isoformat()}",
            ),
            idempotency_key=f"fy-deposit-retry-{row.id}",
        )
    return {
        "position": _view(row),
        "wallet_usdt": format(_wallet_usdt(db, user), "f"),
        "transactions": _transactions(db, user),
    }


def top_up_position(db: Session, user: User, amount: Decimal | str, ip: str = "", roles: list[str] | None = None) -> dict:
    """Add wallet USDT to the live path, or open a path when none is running."""
    ensure_table(db)
    access = access_for(db, user, roles)
    if not access["can_trade"]:
        raise FlashYieldError(403, access["reason"] or "Flash Yield trading is not available on this account")
    open_row = db.scalar(
        select(FlashYieldPosition).where(
            FlashYieldPosition.user_id == user.id,
            FlashYieldPosition.status.in_(_ACTIVE),
        )
    )
    if open_row is None:
        return open_position(db, user, amount, ip=ip, roles=roles)
    if open_row.status != "open":
        raise FlashYieldError(409, "Stop already requested — unwind countdown is running")
    if hold_locks_exit(open_row):
        raise FlashYieldError(403, HOLD_LOCK_MESSAGE)
    try:
        cash = Decimal(amount).quantize(_SCALE, rounding=ROUND_DOWN)
    except Exception as exc:
        raise FlashYieldError(400, "Enter an amount in USDT") from exc
    if cash < MIN_DEPOSIT:
        raise FlashYieldError(400, f"Minimum wallet transfer is {format(MIN_DEPOSIT, 'f')} USDT")
    if _wallet_usdt(db, user) < cash:
        raise FlashYieldError(400, "Not enough USDT in the wallet")
    coin = "usdttrc20" if _available(db, user, "usdttrc20") >= cash else "usdt"
    if _available(db, user, coin) < cash:
        raise FlashYieldError(400, "Not enough USDT in the wallet")
    now = datetime.now(timezone.utc)
    transfer = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency=coin,
        direction="flash_yield",
        amount=cash,
        status="hold",
        note="Flash Yield wallet top-up",
        order_id=f"FY{uuid4().hex[:16]}",
    )
    db.add(transfer)
    db.flush()
    open_row.principal = (Decimal(open_row.principal or 0) + cash).quantize(_SCALE, rounding=ROUND_DOWN)
    open_row.updated_at = now
    db.flush()
    snap = _snapshot(open_row, now)
    value = Decimal(snap["current_value"]).quantize(_SCALE, rounding=ROUND_DOWN)
    open_row.last_marked_value = value
    deposit_tx = _add_tx(
        db,
        open_row,
        kind="deposit",
        amount=cash,
        balance_after=value,
        label="Top-up from wallet",
    )
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="flash_yield_topped_up",
        entity_type="flash_yield",
        entity_id=str(open_row.id),
        after={"principal": format(open_row.principal, "f"), "amount": format(cash, "f")},
        ip_address=ip,
    )
    _notify(db, user.id, f"Flash Yield: added {format(cash, 'f')} USDT from wallet. The live path keeps its current end time.")
    from app.services.whatsapp_service import format_money_tx_message, notify_flash_yield_whatsapp

    notify_flash_yield_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Flash Yield top-up",
            email=user.email,
            amount=format(cash, "f"),
            status="open",
            tx_id=str(deposit_tx.id),
            tx_hash=deposit_tx.tx_hash,
            note=f"Principal {format(open_row.principal, 'f')}",
        ),
        idempotency_key=f"fy-topup-{deposit_tx.id}",
    )
    return {
        "position": _view(open_row, viewer_id=user.id, can_trade=True),
        "wallet_usdt": format(_wallet_usdt(db, user), "f"),
        "transactions": _transactions(db, user),
    }


def early_exit(db: Session, user: User, position_id: UUID, ip: str = "", roles: list[str] | None = None) -> dict:
    """Request stop: enter stopping state with a random 20–36 minute unwind countdown."""
    ensure_table(db)
    access = access_for(db, user, roles)
    if not access["can_trade"]:
        raise FlashYieldError(403, "View access cannot stop Flash Yield. Only the path owner or full-access share can stop.")
    row = db.get(FlashYieldPosition, position_id)
    if row is None or row.organization_id != user.organization_id:
        raise FlashYieldError(404, "Flash Yield position not found")
    if row.status == "stopping":
        raise FlashYieldError(409, "Stop already requested — unwind countdown is running")
    if row.status != "open":
        raise FlashYieldError(400, "That position is already closed")
    mine = row.user_id == user.id
    if not mine and not (access.get("trade_grant") or _is_admin(roles or [])):
        raise FlashYieldError(403, "Only the path owner or a full-access share can stop this Flash Yield path")
    if hold_locks_exit(row):
        raise FlashYieldError(403, HOLD_LOCK_MESSAGE)
    _mark_value_tick(db, row)
    snap = _snapshot(row)
    wait_minutes = random.randint(STOP_WAIT_MIN, STOP_WAIT_MAX)
    now = datetime.now(timezone.utc)
    until = now + timedelta(minutes=wait_minutes)
    row.status = "stopping"
    row.stopping_until = until
    row.note = f"Stopping · unwind ~{wait_minutes} min · est. payout {snap['early_exit_payout']} USDT"
    row.updated_at = now
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="flash_yield_stop_requested",
        entity_type="flash_yield",
        entity_id=str(row.id),
        after={
            "stopping_until": until.isoformat(),
            "wait_minutes": wait_minutes,
            "early_exit_payout": snap["early_exit_payout"],
        },
        ip_address=ip,
    )
    _notify(
        db,
        user.id,
        f"Flash Yield stop requested. Unwinding for about {wait_minutes} minutes, then principal + half profit returns to wallet.",
    )
    from app.services.whatsapp_service import format_money_tx_message, notify_flash_yield_whatsapp

    notify_flash_yield_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Flash Yield stop requested",
            email=user.email,
            amount=snap["early_exit_payout"],
            status="stopping",
            tx_id=str(row.id),
            note=f"Unwind wait {wait_minutes} min (until {until.isoformat()}). Est. principal + half profit.",
        ),
        idempotency_key=f"fy-stop-{row.id}",
    )
    return {
        "position": _view(row),
        "wallet_usdt": format(_wallet_usdt(db, user), "f"),
        "transactions": _transactions(db, user),
    }


def tick_all(db: Session) -> int:
    """Server-side clock: profit txs, hourly progress WA, weekend hold, stop finalization, maturity."""
    ensure_table(db)
    synced = _sync_soft_reset_schedule(db)
    weekend = _notify_weekend_transitions(db, user_id=None)
    ticks = _record_open_ticks(db, user_id=None)
    progress = _notify_progress_whatsapp(db, user_id=None)
    stopped = _finalize_stops(db, organization_id=None, user_id=None)
    completed = _complete_due(db, organization_id=None, user_id=None)
    return synced + weekend + ticks + progress + stopped + completed


def progress_fraction(elapsed_ratio: float, seed: int) -> float:
    """Map 0..1 elapsed to 0..1 profit progress (value = principal * (1 + progress)).

    Ends at exactly 1.0 when elapsed_ratio >= 1. Non-uniform rise/fall via seeded waves.
    """
    t = min(1.0, max(0.0, float(elapsed_ratio)))
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    rng = random.Random(seed)
    amp1 = 0.18 + rng.random() * 0.22
    amp2 = 0.08 + rng.random() * 0.14
    freq1 = 1.5 + rng.random() * 2.5
    freq2 = 3.0 + rng.random() * 4.0
    phase1 = rng.random() * math.tau
    phase2 = rng.random() * math.tau
    wobble = amp1 * math.sin(math.tau * freq1 * t + phase1) + amp2 * math.sin(math.tau * freq2 * t + phase2)
    raw = t + t * (1.0 - t) * wobble
    return min(1.05, max(0.0, raw)) if t < 0.995 else min(1.0, max(0.0, raw * 0.85 + t * 0.15))


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _soft_reset_candidate(row: FlashYieldPosition) -> bool:
    if getattr(row, "status", None) not in _ACTIVE:
        return False
    principal = Decimal(row.principal or 0)
    if abs(principal - SOFT_RESET_PRINCIPAL) > Decimal("0.00000001"):
        return False
    started = _aware(row.started_at)
    return started < SOFT_RESET_AT


def _soft_reset_applies(row: FlashYieldPosition, now: datetime) -> bool:
    return now >= SOFT_RESET_AT and _soft_reset_candidate(row)


def _soft_reset_ends_at() -> datetime:
    return SOFT_RESET_AT + SOFT_RESET_REMAINING


def _weekend_holds(started: datetime, ends: datetime) -> list[tuple[datetime, datetime]]:
    """Weekend pause windows in UTC: Sat 01:00 → Mon 01:00 Africa/Kampala."""
    if ends <= started:
        return []
    local_start = _aware(started).astimezone(DESK_TZ)
    local_ends = _aware(ends).astimezone(DESK_TZ)
    # Nearest Saturday 01:00 on or before local_start's calendar week.
    days_since_sat = (local_start.weekday() - 5) % 7
    cursor = (local_start - timedelta(days=days_since_sat)).replace(
        hour=WEEKEND_HOLD_START_HOUR,
        minute=0,
        second=0,
        microsecond=0,
    )
    if cursor > local_start:
        cursor -= timedelta(days=7)
    windows: list[tuple[datetime, datetime]] = []
    guard = 0
    while cursor <= local_ends and guard < 12:
        pause_start = cursor.astimezone(timezone.utc)
        pause_end = (cursor + timedelta(hours=WEEKEND_HOLD_HOURS)).astimezone(timezone.utc)
        if pause_end > started and pause_start < ends:
            windows.append((pause_start, pause_end))
        cursor += timedelta(days=7)
        guard += 1
    return windows


def _extend_through_weekend(anchor: datetime, base_ends: datetime) -> datetime:
    """Keep active run-time equal to (base_ends - anchor) by pushing maturity past weekend holds."""
    intended = max((_aware(base_ends) - _aware(anchor)).total_seconds(), 0.0)
    ends = _aware(base_ends)
    for _ in range(8):
        pauses = _weekend_holds(anchor, ends)
        active = _active_seconds(anchor, ends, pauses)
        gap = intended - active
        if abs(gap) < 1.0:
            return ends
        ends = ends + timedelta(seconds=gap)
    return ends


def _nominal_ends(row: FlashYieldPosition, now: datetime) -> datetime:
    started = _aware(row.started_at)
    if _soft_reset_applies(row, now):
        return _soft_reset_ends_at()
    return started + DURATION


def _path_ends(row: FlashYieldPosition, now: datetime | None = None) -> datetime:
    """Effective maturity: soft-reset, weekend, and manual hold extensions."""
    now = now or datetime.now(timezone.utc)
    started = _aware(row.started_at)
    nominal = _nominal_ends(row, now)
    anchor = max(SOFT_RESET_AT, started) if _soft_reset_applies(row, now) else started
    ends = _extend_through_weekend(anchor, nominal)
    for pause_start, pause_end in _manual_holds(row):
        ends = ends + (pause_end - pause_start)
    # Keep any admin-extended maturity that is already further out than the formula.
    stored = _aware(row.ends_at) if getattr(row, "ends_at", None) is not None else ends
    return max(ends, stored)


def _sync_soft_reset_schedule(db: Session) -> int:
    """Persist effective ends_at (soft reset + weekend holds) for maturity ticks."""
    now = datetime.now(timezone.utc)
    updated = 0
    rows = db.scalars(select(FlashYieldPosition).where(FlashYieldPosition.status.in_(_ACTIVE))).all()
    for row in rows:
        target = _path_ends(row, now)
        current = _aware(row.ends_at)
        if abs((current - target).total_seconds()) > 1:
            row.ends_at = target
            row.updated_at = now
            updated += 1
    if updated:
        db.flush()
    return updated


def _analysis_pauses(started: datetime, ends: datetime, seed: int, *, schedule_from: datetime) -> list[tuple[datetime, datetime]]:
    """1h analysis pauses: first starts randomly within 1h of schedule_from, then every 2h of run time."""
    if ends <= started:
        return []
    anchor = max(started, schedule_from)
    if anchor >= ends:
        return []
    rng = random.Random(int(seed) ^ 0xA11A5E)
    cursor = anchor + timedelta(seconds=rng.uniform(0.0, ANALYSIS_PAUSE.total_seconds()))
    windows: list[tuple[datetime, datetime]] = []
    while cursor < ends:
        pause_end = min(cursor + ANALYSIS_PAUSE, ends)
        if pause_end > started:
            windows.append((max(cursor, started), pause_end))
        cursor = pause_end + ANALYSIS_RUN
    return windows


def _merge_pauses(*groups: list[tuple[datetime, datetime]]) -> list[tuple[datetime, datetime]]:
    items = sorted(((_aware(a), _aware(b)) for group in groups for a, b in group), key=lambda pair: pair[0])
    if not items:
        return []
    merged: list[tuple[datetime, datetime]] = [items[0]]
    for start, end in items[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _active_seconds(start: datetime, end: datetime, pauses: list[tuple[datetime, datetime]]) -> float:
    if end <= start:
        return 0.0
    total = (end - start).total_seconds()
    blocked = 0.0
    for pause_start, pause_end in pauses:
        lo = max(start, pause_start)
        hi = min(end, pause_end)
        if hi > lo:
            blocked += (hi - lo).total_seconds()
    return max(0.0, total - blocked)


def _pause_at(now: datetime, pauses: list[tuple[datetime, datetime]]) -> tuple[datetime, datetime] | None:
    for pause_start, pause_end in pauses:
        if pause_start <= now < pause_end:
            return pause_start, pause_end
    return None


def next_monday_resume(now: datetime | None = None) -> datetime:
    """Next Monday 01:00 Africa/Kampala, matching the weekend-hold resume."""
    now = now or datetime.now(timezone.utc)
    local = _aware(now).astimezone(DESK_TZ)
    days_ahead = (0 - local.weekday()) % 7
    candidate = (local + timedelta(days=days_ahead)).replace(
        hour=WEEKEND_HOLD_START_HOUR,
        minute=0,
        second=0,
        microsecond=0,
    )
    if candidate <= local:
        candidate += timedelta(days=7)
    return candidate.astimezone(timezone.utc)


def hold_locks_exit(row: FlashYieldPosition, now: datetime | None = None) -> bool:
    """True while a manual or weekend hold is active — stop and withdraw stay locked."""
    now = now or datetime.now(timezone.utc)
    started = _aware(row.started_at)
    ends = _aware(row.ends_at) if getattr(row, "ends_at", None) is not None else now
    if _pause_at(now, _manual_holds(row)) is not None:
        return True
    return _pause_at(now, _weekend_holds(started, ends)) is not None


def _manual_holds(row: FlashYieldPosition) -> list[tuple[datetime, datetime]]:
    """Admin/manual hold windows stored on the position (paused_from → paused_until)."""
    until_raw = getattr(row, "paused_until", None)
    if until_raw is None:
        return []
    until = _aware(until_raw)
    from_raw = getattr(row, "paused_from", None)
    start = _aware(from_raw) if from_raw is not None else until - timedelta(hours=2)
    if until <= start:
        return []
    return [(start, until)]


def pause_open_paths(
    db: Session,
    *,
    hours: float = 2.0,
    until: datetime | None = None,
    note: str = "",
) -> list[dict]:
    """Freeze open Flash Yield paths until ``until`` (or for ``hours``) and push maturity."""
    ensure_table(db)
    now = datetime.now(timezone.utc)
    if until is not None:
        until = _aware(until)
        wait = until - now
        hours = max(wait.total_seconds() / 3600.0, 0.0)
    else:
        if hours <= 0:
            raise FlashYieldError(400, "Pause hours must be positive")
        wait = timedelta(hours=hours)
        until = now + wait
    if wait.total_seconds() <= 0:
        raise FlashYieldError(400, "Pause end must be in the future")
    label = note.strip() or "Bank holiday hold"
    out: list[dict] = []
    rows = list(db.scalars(select(FlashYieldPosition).where(FlashYieldPosition.status == "open")).all())
    for row in rows:
        snap = _snapshot(row, now)
        # Clear any prior hold so `_path_ends` does not stack duplicate extensions.
        row.paused_from = None
        row.paused_until = None
        base_ends = _aware(row.ends_at)
        row.paused_from = now
        row.paused_until = until
        row.ends_at = max(base_ends + wait, _path_ends(row, now))
        row.last_marked_value = Decimal(snap["current_value"])
        row.note = (
            f"Bank holiday hold until {until.astimezone(DESK_TZ).strftime('%a %d %b %H:%M %Z')} · "
            f"held {snap['current_value']} USDT · stop/withdraw locked"
        )
        row.updated_at = now
        write_audit(
            db,
            organization_id=row.organization_id,
            actor_user_id=row.user_id,
            action="flash_yield_manual_pause",
            entity_type="flash_yield",
            entity_id=str(row.id),
            after={
                "paused_from": now.isoformat(),
                "paused_until": until.isoformat(),
                "held_value": snap["current_value"],
                "hours": hours,
                "note": label,
            },
            ip_address="",
        )
        out.append(
            {
                "id": str(row.id),
                "paused_from": now.isoformat(),
                "paused_until": until.isoformat(),
                "held_value": snap["current_value"],
                "ends_at": row.ends_at.isoformat(),
                "note": row.note,
            }
        )
    db.flush()
    return out


def _valuation_fraction(row: FlashYieldPosition, now: datetime, started: datetime, ends: datetime) -> tuple[float, float, str, str, int, str]:
    """Return progress frac, wall elapsed ratio helper, phase, term, pause_remaining, pause_until."""
    seed = int(row.curve_seed or 0)
    total = max((ends - started).total_seconds(), 1.0)
    elapsed = max(0.0, (now - started).total_seconds())
    ratio = min(1.0, elapsed / total)
    pause_left = 0
    pause_until = ""

    soft = _soft_reset_applies(row, now)
    weekend = _weekend_holds(started, ends)
    analysis = (
        _analysis_pauses(started, ends, seed, schedule_from=max(SOFT_RESET_AT, started))
        if soft
        else []
    )
    manual = _manual_holds(row)
    pauses = _merge_pauses(weekend, manual, analysis)
    weekend_now = _pause_at(now, weekend)
    manual_now = _pause_at(now, manual)
    analysis_now = _pause_at(now, analysis)
    active_pause = weekend_now or manual_now or analysis_now
    valuation_now = active_pause[0] if active_pause else now
    if active_pause is not None:
        pause_left = max(0, int((active_pause[1] - now).total_seconds()))
        pause_until = active_pause[1].isoformat()

    anchor = max(SOFT_RESET_AT, started) if soft else started
    eff_now = _active_seconds(anchor, min(valuation_now, ends), pauses)
    eff_total = _active_seconds(anchor, ends, pauses)
    local_ratio = 1.0
    if eff_total <= 1.0 or valuation_now >= ends:
        shaped = 1.0
    else:
        local_ratio = min(1.0, max(0.0, eff_now / eff_total))
        shaped = progress_fraction(local_ratio, seed)

    if soft:
        soft_frac = float((SOFT_RESET_VALUE - row.principal) / row.principal) if row.principal else 0.0
        soft_frac = min(0.98, max(0.0, soft_frac))
        frac = soft_frac + (1.0 - soft_frac) * shaped
    else:
        frac = shaped

    if ratio < 1.0:
        frac = min(frac, 0.98)
    else:
        frac = 1.0

    if row.status != "stopping" and weekend_now is not None:
        phase = "weekend"
        term = WEEKEND_MESSAGE
    elif row.status != "stopping" and manual_now is not None:
        phase = "hold"
        term = HOLD_MESSAGE
    elif row.status != "stopping" and analysis_now is not None:
        phase = "analysis"
        term = ANALYSIS_MESSAGE
    else:
        phase = "rise" if _instant_slope(local_ratio, seed) >= 0 else "fall"
        term = _term(seed, elapsed)
    return frac, ratio, phase, term, pause_left, pause_until


def _snapshot(row: FlashYieldPosition, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    started = _aware(row.started_at)
    ends = _path_ends(row, now)
    total = max((ends - started).total_seconds(), 1.0)
    elapsed = max(0.0, (now - started).total_seconds())
    if row.status not in _ACTIVE:
        payout = Decimal(row.payout_amount or 0)
        profit = max(Decimal("0"), payout - row.principal)
        return {
            "elapsed_seconds": int(min(elapsed, total)),
            "remaining_seconds": 0,
            "stopping_remaining_seconds": 0,
            "stopping_until": "",
            "analysis_remaining_seconds": 0,
            "analysis_until": "",
            "progress": "1.0000" if row.status == "completed" else format((profit / row.principal) if row.principal else 0, "f"),
            "current_value": format(payout, "f"),
            "profit": format(profit, "f"),
            "early_exit_payout": format(payout, "f"),
            "term": _term(row.curve_seed, elapsed),
            "phase": "settled",
        }
    frac, ratio, phase, term, analysis_left, analysis_until = _valuation_fraction(row, now, started, ends)
    value = (row.principal * (Decimal("1") + Decimal(str(frac)))).quantize(_SCALE, rounding=ROUND_DOWN)
    marked = Decimal(getattr(row, "last_marked_value", 0) or 0)
    if hold_locks_exit(row, now) and marked >= row.principal:
        value = marked.quantize(_SCALE, rounding=ROUND_DOWN)
        if row.principal:
            frac = float((value - row.principal) / row.principal)
    profit = (value - row.principal).quantize(_SCALE, rounding=ROUND_DOWN)
    early = (row.principal + (profit / Decimal("2"))).quantize(_SCALE, rounding=ROUND_DOWN)
    stop_left = 0
    stop_until = ""
    if row.status == "stopping" and getattr(row, "stopping_until", None):
        until = _aware(row.stopping_until)
        stop_left = max(0, int((until - now).total_seconds()))
        stop_until = until.isoformat()
        phase = "stopping"
        term = "Stopping · unwinding path"
    return {
        "elapsed_seconds": int(elapsed),
        "remaining_seconds": max(0, int((ends - now).total_seconds())),
        "stopping_remaining_seconds": stop_left,
        "stopping_until": stop_until,
        "analysis_remaining_seconds": analysis_left,
        "analysis_until": analysis_until,
        "progress": f"{frac:.4f}",
        "current_value": format(value, "f"),
        "profit": format(profit, "f"),
        "early_exit_payout": format(early, "f"),
        "term": term,
        "phase": phase,
        "ends_at_effective": ends.isoformat(),
    }


def _instant_slope(ratio: float, seed: int) -> float:
    eps = 0.002
    a = progress_fraction(max(0.0, ratio - eps), seed)
    b = progress_fraction(min(1.0, ratio + eps), seed)
    return b - a


def _term(seed: int, elapsed: float) -> str:
    idx = (int(seed) + int(elapsed // 17)) % len(TECH_TERMS)
    return TECH_TERMS[idx]


def _view(
    row: FlashYieldPosition,
    *,
    viewer_id: UUID | None = None,
    can_trade: bool = True,
    share_control: bool = False,
) -> dict:
    snap = _snapshot(row)
    mine = viewer_id is not None and row.user_id == viewer_id
    ends_display = snap.pop("ends_at_effective", None) or (row.ends_at.isoformat() if row.ends_at else "")
    return {
        "id": str(row.id),
        "principal": format(row.principal, "f"),
        "currency": row.currency,
        "status": row.status,
        "started_at": row.started_at.isoformat() if row.started_at else "",
        "ends_at": ends_display,
        "closed_at": row.closed_at.isoformat() if row.closed_at else "",
        "payout_amount": format(row.payout_amount or 0, "f"),
        "note": row.note,
        "product": PRODUCT_NAME,
        "tagline": PRODUCT_TAGLINE,
        "duration_hours": _duration_hours(row),
        "owner_user_id": str(row.user_id),
        "mine": mine,
        "can_stop": bool(
            can_trade
            and row.status == "open"
            and (mine or share_control)
            and not hold_locks_exit(row)
        ),
        "hold_locked": hold_locks_exit(row),
        **snap,
    }


def _owned_open(db: Session, user: User, position_id: UUID) -> FlashYieldPosition:
    row = db.get(FlashYieldPosition, position_id)
    if row is None or row.user_id != user.id or row.organization_id != user.organization_id:
        raise FlashYieldError(404, "Flash Yield position not found")
    if row.status == "stopping":
        raise FlashYieldError(409, "Stop already requested — unwind countdown is running")
    if row.status != "open":
        raise FlashYieldError(400, "That position is already closed")
    return row


def _record_open_ticks(db: Session, user_id: UUID | None) -> int:
    q = select(FlashYieldPosition).where(FlashYieldPosition.status.in_(_ACTIVE))
    if user_id is not None:
        q = q.where(FlashYieldPosition.user_id == user_id)
    count = 0
    for row in db.scalars(q).all():
        if _mark_value_tick(db, row):
            count += 1
    return count


def _mark_value_tick(db: Session, row: FlashYieldPosition) -> bool:
    if row.status not in _ACTIVE:
        return False
    if hold_locks_exit(row):
        return False
    snap = _snapshot(row)
    value = Decimal(snap["current_value"]).quantize(_SCALE, rounding=ROUND_DOWN)
    marked = Decimal(getattr(row, "last_marked_value", None) or row.principal or 0).quantize(_SCALE, rounding=ROUND_DOWN)
    delta = (value - marked).quantize(_SCALE, rounding=ROUND_DOWN)
    if abs(delta) < _TICK_FLOOR:
        return False
    kind = "profit" if delta > 0 else "slip"
    label = snap["term"] if kind == "profit" else f"Pullback · {snap['term']}"
    _add_tx(db, row, kind=kind, amount=abs(delta), balance_after=value, label=label)
    row.last_marked_value = value
    row.updated_at = datetime.now(timezone.utc)
    db.flush()
    return True


def _add_tx(
    db: Session,
    row: FlashYieldPosition,
    *,
    kind: str,
    amount: Decimal,
    balance_after: Decimal,
    label: str,
) -> FlashYieldTransaction:
    tx = FlashYieldTransaction(
        id=uuid4(),
        organization_id=row.organization_id,
        user_id=row.user_id,
        position_id=row.id,
        kind=kind,
        amount=amount.quantize(_SCALE, rounding=ROUND_DOWN),
        balance_after=balance_after.quantize(_SCALE, rounding=ROUND_DOWN),
        label=(label or kind)[:160],
        tx_hash=f"0x{uuid4().hex}{uuid4().hex[:8]}",
        created_at=datetime.now(timezone.utc),
    )
    db.add(tx)
    db.flush()
    return tx


def _transactions(db: Session, user: User, limit: int = 80, *, include_org_active: bool = False) -> list[dict]:
    if include_org_active:
        active_ids = select(FlashYieldPosition.id).where(
            FlashYieldPosition.organization_id == user.organization_id,
            FlashYieldPosition.status.in_(_ACTIVE),
        )
        rows = list(
            db.scalars(
                select(FlashYieldTransaction)
                .where(
                    FlashYieldTransaction.organization_id == user.organization_id,
                    (FlashYieldTransaction.user_id == user.id) | (FlashYieldTransaction.position_id.in_(active_ids)),
                )
                .order_by(FlashYieldTransaction.created_at.desc())
                .limit(limit)
            ).all()
        )
    else:
        rows = list(
            db.scalars(
                select(FlashYieldTransaction)
                .where(
                    FlashYieldTransaction.organization_id == user.organization_id,
                    FlashYieldTransaction.user_id == user.id,
                )
                .order_by(FlashYieldTransaction.created_at.desc())
                .limit(limit)
            ).all()
        )
    return [_tx_view(row) for row in rows]


def _tx_view(row: FlashYieldTransaction) -> dict:
    return {
        "id": str(row.id),
        "position_id": str(row.position_id),
        "kind": row.kind,
        "amount": format(row.amount or 0, "f"),
        "balance_after": format(row.balance_after or 0, "f"),
        "label": row.label,
        "tx_hash": row.tx_hash,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _notify_weekend_transitions(db: Session, user_id: UUID | None) -> int:
    """WhatsApp once when a weekend hold starts or ends."""
    from app.services.whatsapp_service import notify_flash_yield_whatsapp

    now = datetime.now(timezone.utc)
    q = select(FlashYieldPosition).where(FlashYieldPosition.status.in_(_ACTIVE))
    if user_id is not None:
        q = q.where(FlashYieldPosition.user_id == user_id)
    sent = 0
    for row in db.scalars(q).all():
        started = _aware(row.started_at)
        ends = _path_ends(row, now)
        weekends = _weekend_holds(started, ends)
        active = _pause_at(now, weekends)
        user = db.get(User, row.user_id)
        email = user.email if user is not None else str(row.user_id)
        snap = _snapshot(row, now)
        if active is not None:
            key = f"fy-weekend-hold-{row.id}-{int(active[0].timestamp())}"
            text = (
                f"Flash Yield weekend hold\n"
                f"User: {email}\n"
                f"Principal: {format(row.principal, 'f')} USDT\n"
                f"Current: {snap['current_value']} USDT\n"
                f"{WEEKEND_MESSAGE}\n"
                f"Resumes: {active[1].astimezone(DESK_TZ).strftime('%a %d %b %H:%M %Z')}"
            )
            if notify_flash_yield_whatsapp(db, row.organization_id, text, idempotency_key=key):
                sent += 1
            continue
        # Just resumed: notify once for the weekend window that ended most recently.
        recent = [w for w in weekends if w[1] <= now]
        if not recent:
            continue
        last_start, last_end = recent[-1]
        if now - last_end > timedelta(hours=2):
            continue
        key = f"fy-weekend-resume-{row.id}-{int(last_start.timestamp())}"
        text = (
            f"Flash Yield resumed\n"
            f"User: {email}\n"
            f"Principal: {format(row.principal, 'f')} USDT\n"
            f"Current: {snap['current_value']} USDT\n"
            f"{WEEKEND_RESUME_MESSAGE}\n"
            f"Path left: {formatClock(int(snap['remaining_seconds']))}"
        )
        if notify_flash_yield_whatsapp(db, row.organization_id, text, idempotency_key=key):
            sent += 1
    return sent


def _notify_progress_whatsapp(db: Session, user_id: UUID | None) -> int:
    """Every hour while a path is live → WhatsApp profit / hold follow-up to admin."""
    from app.services.whatsapp_service import notify_flash_yield_whatsapp

    now = datetime.now(timezone.utc)
    q = select(FlashYieldPosition).where(FlashYieldPosition.status.in_(_ACTIVE))
    if user_id is not None:
        q = q.where(FlashYieldPosition.user_id == user_id)
    sent = 0
    for row in db.scalars(q).all():
        last = getattr(row, "last_progress_at", None) or row.started_at
        if last is not None and last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        if last is not None and (now - last) < PROGRESS_WHATSAPP_EVERY:
            continue
        snap = _snapshot(row, now)
        user = db.get(User, row.user_id)
        email = user.email if user is not None else str(row.user_id)
        pct = int(float(snap["progress"]) * 100)
        status_line = "stopping" if row.status == "stopping" else snap["phase"]
        text = (
            f"Flash Yield progress update\n"
            f"User: {email}\n"
            f"Principal: {format(row.principal, 'f')} USDT\n"
            f"Current: {snap['current_value']} USDT\n"
            f"Profit: {snap['profit']} USDT ({pct}%)\n"
            f"Status: {status_line} · {snap['term']}\n"
            f"Path left: {formatClock(int(snap['remaining_seconds']))}"
        )
        if snap.get("phase") == "weekend" and snap.get("analysis_remaining_seconds"):
            text += f"\nHold left: {formatClock(int(snap['analysis_remaining_seconds']))}"
        if row.status == "stopping":
            text += f"\nStop countdown: {formatClock(int(snap['stopping_remaining_seconds']))}"
        key = f"fy-progress-{row.id}-{int(now.timestamp() // 3600)}"
        if notify_flash_yield_whatsapp(db, row.organization_id, text, idempotency_key=key):
            sent += 1
        row.last_progress_at = now
        row.last_roi_notified = max(int(getattr(row, "last_roi_notified", 0) or 0), pct)
        db.flush()
    return sent


def formatClock(total: int) -> str:
    s = max(0, int(total))
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    return f"{h}h {m:02d}m {sec:02d}s"


def _finalize_stops(db: Session, organization_id: UUID | None, user_id: UUID | None) -> int:
    """When stopping countdown ends, settle principal + half profit and WhatsApp admin."""
    from app.services.whatsapp_service import format_money_tx_message, notify_flash_yield_whatsapp

    now = datetime.now(timezone.utc)
    q = select(FlashYieldPosition).where(
        FlashYieldPosition.status == "stopping",
        FlashYieldPosition.stopping_until.is_not(None),
        FlashYieldPosition.stopping_until <= now,
    )
    if organization_id is not None:
        q = q.where(FlashYieldPosition.organization_id == organization_id)
    if user_id is not None:
        q = q.where(FlashYieldPosition.user_id == user_id)
    done = 0
    for row in db.scalars(q).all():
        if hold_locks_exit(row, now):
            continue
        _mark_value_tick(db, row)
        snap = _snapshot(row, now)
        profit = Decimal(snap["profit"])
        payout = (row.principal + (profit / Decimal("2"))).quantize(_SCALE, rounding=ROUND_DOWN)
        if payout < row.principal:
            payout = row.principal
        withdraw_tx = _settle(
            db,
            row,
            payout=payout,
            status="exited_early",
            note=f"Stop completed. Profit share {format(profit / 2, 'f')} USDT.",
        )
        write_audit(
            db,
            organization_id=row.organization_id,
            actor_user_id=row.user_id,
            actor_type="system",
            action="flash_yield_stop_completed",
            entity_type="flash_yield",
            entity_id=str(row.id),
            after={"payout": format(payout, "f"), "profit_half": format(profit / 2, "f")},
        )
        _notify(db, row.user_id, f"Flash Yield stop complete: {format(payout, 'f')} USDT returned (half of accrued profit).")
        owner = db.get(User, row.user_id)
        owner_label = owner.email if owner is not None else str(row.user_id)
        notify_flash_yield_whatsapp(
            db,
            row.organization_id,
            format_money_tx_message(
                title="Flash Yield stop completed",
                email=owner_label,
                amount=format(payout, "f"),
                status="exited_early",
                tx_id=str(withdraw_tx.id) if withdraw_tx else str(row.id),
                tx_hash=withdraw_tx.tx_hash if withdraw_tx else "",
                note=f"Principal + half profit ({format(profit / 2, 'f')} USDT)",
            ),
            idempotency_key=f"fy-withdraw-{row.id}",
        )
        done += 1
    return done


def _complete_due(db: Session, organization_id: UUID | None, user_id: UUID | None) -> int:
    now = datetime.now(timezone.utc)
    q = select(FlashYieldPosition).where(FlashYieldPosition.status == "open")
    if organization_id is not None:
        q = q.where(FlashYieldPosition.organization_id == organization_id)
    if user_id is not None:
        q = q.where(FlashYieldPosition.user_id == user_id)
    done = 0
    for row in db.scalars(q).all():
        if hold_locks_exit(row, now):
            continue
        if _path_ends(row, now) > now:
            continue
        _mark_value_tick(db, row)
        from app.services.whatsapp_service import format_money_tx_message, notify_flash_yield_whatsapp

        if int(getattr(row, "last_roi_notified", 0) or 0) < 100:
            user = db.get(User, row.user_id)
            email = user.email if user is not None else str(row.user_id)
            notify_flash_yield_whatsapp(
                db,
                row.organization_id,
                f"Flash Yield ROI 100% (matured)\nUser: {email}\nPrincipal: {format(row.principal, 'f')} → payout {format(row.principal * 2, 'f')} USDT",
                idempotency_key=f"fy-roi-{row.id}-100",
            )
            row.last_roi_notified = 100
        payout = (row.principal * Decimal("2")).quantize(_SCALE, rounding=ROUND_DOWN)
        withdraw_tx = _settle(db, row, payout=payout, status="completed", note="Flash Yield matured at 2×.")
        write_audit(
            db,
            organization_id=row.organization_id,
            actor_user_id=row.user_id,
            actor_type="system",
            action="flash_yield_completed",
            entity_type="flash_yield",
            entity_id=str(row.id),
            after={"payout": format(payout, "f")},
        )
        _notify(db, row.user_id, f"Flash Yield complete: {format(payout, 'f')} USDT credited (2×).")
        owner = db.get(User, row.user_id)
        owner_label = owner.email if owner is not None else str(row.user_id)
        notify_flash_yield_whatsapp(
            db,
            row.organization_id,
            format_money_tx_message(
                title="Flash Yield withdraw",
                email=owner_label,
                amount=format(payout, "f"),
                status="completed",
                tx_id=str(withdraw_tx.id) if withdraw_tx else str(row.id),
                tx_hash=withdraw_tx.tx_hash if withdraw_tx else "",
                note="Matured 2× payout to wallet",
            ),
            idempotency_key=f"fy-withdraw-{row.id}",
        )
        done += 1
    return done


def _settle(db: Session, row: FlashYieldPosition, *, payout: Decimal, status: str, note: str) -> FlashYieldTransaction:
    now = datetime.now(timezone.utc)
    if row.transfer_id:
        held = db.get(AssetTransfer, row.transfer_id)
        if held is not None and held.status == "hold":
            held.status = "released"
            held.note = note
    db.add(
        AssetTransfer(
            organization_id=row.organization_id,
            user_id=row.user_id,
            currency=row.currency or "usdttrc20",
            direction="deposit",
            amount=payout,
            status="posted",
            note=note,
            order_id=f"FYOUT{row.id.hex[:16]}",
            provider_id="flash_yield",
        )
    )
    label = "Withdraw matured 2× to wallet" if status == "completed" else "Withdraw early exit to wallet"
    tx = _add_tx(db, row, kind="withdraw", amount=payout, balance_after=payout, label=label)
    row.status = status
    row.payout_amount = payout
    row.closed_at = now
    row.last_marked_value = payout
    row.note = note
    row.updated_at = now
    db.flush()
    return tx


def _wallet_usdt(db: Session, user: User) -> Decimal:
    return (_available(db, user, "usdttrc20") + _available(db, user, "usdt")).quantize(_SCALE, rounding=ROUND_DOWN)


def _notify(db: Session, user_id: UUID, text: str) -> None:
    try:
        from app.services.telegram_notice_service import notify_user

        notify_user(db, user_id, text)
    except Exception:
        return
