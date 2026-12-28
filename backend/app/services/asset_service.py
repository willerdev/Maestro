from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.payments import PaymentProviderError, connector_for
from app.core.encryption import decrypt_json
from app.domain.audit import write_audit
from app.models.chain_entities import ContractStake
from app.models.entities import AssetTransfer, Organization, PaymentProviderConfig, User
from app.services.payment_service import PaymentError, _callback_url, _public_wallet_detail, create_payment

CREDIT_PURPOSES = {
    "earnings": "Earnings",
    "mining_rewards": "Mining rewards",
    "blockchain_rewards": "Blockchain rewards",
    "trading_profit": "Trading profit",
    "contract_yield": "Contract yield",
    "bonus": "Bonus",
    "referral": "Referral",
    "adjustment": "Adjustment",
}
_CREDIT_ALIASES = {
    "earning": "earnings",
    "mining": "mining_rewards",
    "mining_reward": "mining_rewards",
    "blockchain": "blockchain_rewards",
    "blockchain_reward": "blockchain_rewards",
    "trading": "trading_profit",
    "contract": "contract_yield",
    "yield": "contract_yield",
}

_COIN = re.compile(r"^[A-Za-z0-9]{2,20}$")
_ADDRESS = re.compile(r"^[A-Za-z0-9]{26,128}$")
_SCALE = Decimal("0.00000001")
_MAX = Decimal("1000000000000")
_POSTED = {"finished", "completed", "success"}
_FAILED = {"failed", "rejected", "expired", "refunded"}
_HELD_WITHDRAW = {"requested", "pending", "posted", "paused"}
_OPEN_WITHDRAW = {"requested", "pending"}
_DAILY_ROI = Decimal("0.10")
_MONEY = Decimal("0.01")
WITHDRAW_FEE = Decimal("1.30")
_USDT_COINS = {"usdttrc20", "usdt"}


class AssetError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def credit_purpose(code: object) -> tuple[str, str]:
    raw = str(code or "earnings").strip().lower().replace(" ", "_").replace("-", "_")
    key = _CREDIT_ALIASES.get(raw, raw) or "earnings"
    label = CREDIT_PURPOSES.get(key)
    if not label:
        raise AssetError(400, "Choose what this credit is for")
    return key, label


def credit_label(row: AssetTransfer) -> tuple[str, str]:
    code = str(row.provider_id or "").strip().lower()
    if row.direction == "flash_yield":
        return "flash_yield", "Flash Yield deposit"
    if code == "flash_yield" and row.direction == "deposit":
        return "flash_yield_withdraw", "Flash Yield withdraw"
    if code in CREDIT_PURPOSES:
        return code, CREDIT_PURPOSES[code]
    note = str(row.note or "").strip()
    if row.direction == "deposit" and (note in {"Wallet credit", "Earnings"} or str(row.order_id or "").startswith("AD")):
        return "earnings", "Earnings"
    for key, label in CREDIT_PURPOSES.items():
        if note == label:
            return key, label
    return "", ""


def wallet_feed(db: Session, user: User) -> dict:
    from app.services.payment_service import public_deposit_address

    config = _nowpayments(db, user, required=False)
    address = public_deposit_address(db, user.organization_id)
    return {
        "configured": config is not None or bool(address),
        "provider": "" if config is None else config.provider,
        "deposit_address": address,
        "transfers": [_payload(row) for row in _rows(db, user)],
    }


def asset_home(db: Session, user: User) -> dict:
    feed = wallet_feed(db, user)
    roi = wallet_roi(db, user)
    try:
        from app.services.day_wallet_service import open_day_wallets
        from app.services.pending_service import pending_journal

        day_wallets = [{key: value for key, value in row.items() if key != "atomic"} for row in open_day_wallets(db, user)]
        pending = pending_journal(db, user)
    except Exception:
        day_wallets = []
        pending = {"lines": []}
    return {
        "configured": feed["configured"],
        "provider": feed["provider"],
        "balances": _balances(db, user),
        "operational_funds": format(roi["operational_funds"], "f"),
        "today_profit": format(roi["today_profit"], "f"),
        "pnl": format(roi["pnl"], "f"),
        "working_days": roi["working_days"],
        "daily_rate": roi["daily_rate"],
        "roi_mode": roi["roi_mode"],
        "income_stream": roi["income_stream"],
        "investment_project": bool(roi.get("investment_project")),
        "investment_closing": bool(roi.get("investment_closing")),
        "investment_closes_at": roi.get("investment_closes_at") or "",
        "investment_hours_left": int(roi.get("investment_hours_left") or 0),
        "transfers": feed["transfers"],
        "day_wallets": day_wallets,
        "pending": pending,
        "deposit_address": feed.get("deposit_address") or "",
        "deposit_network": "USDT TRC20",
    }


_REVENUE_ORDER_PREFIXES = ("AD", "CY", "PC", "PR", "CT", "CR", "EX", "IR")
_REVENUE_NOTE_MARKERS = (
    "pcoin conversion",
    "contract profit",
    "contract income",
    "contract weekly",
    "contract completed",
    "contract cancelled",
    "contract yield",
    "project coming",
    "operating expense",
    "mining upgrade",
    "mining rewards",
    "wallet credit",
    "wallet balance",
    "manual credit",
    "blockchain rewards",
    "trading profit",
    "daily 10%",
    "investment daily",
    "sender from",
    "metaapi from",
    "massireapi from",
    "render from",
)
_ROI_ORDER_PREFIX = "IR"
_ROI_NOTE = "Daily 10% profit"
_ROI_WITHDRAW_NOTE = "Investment daily profit"


def is_funding_deposit(row: AssetTransfer) -> bool:
    """True only for real USDT deposits, not credits, conversions, or other revenue."""
    if row.direction != "deposit" or row.status != "posted":
        return False
    if str(row.currency or "").lower() not in {"usdttrc20", "usdt"}:
        return False
    if credit_label(row)[0]:
        return False
    note = str(row.note or "").strip()
    low = note.lower()
    order = str(row.order_id or "")
    provider = str(row.provider_id or "").strip().lower()
    if any(low.startswith(marker) or marker in low for marker in _REVENUE_NOTE_MARKERS):
        return False
    if any(order.startswith(prefix) for prefix in _REVENUE_ORDER_PREFIXES):
        return False
    if provider == "manual_deposit" or note == "Confirmed":
        return True
    # Settled payment deposits that still have a pay address / invoice.
    if not note and order and (str(row.address or "").strip() or str(row.invoice_url or "").strip()):
        return True
    return False


def contract_principal_held(db: Session, user: User) -> Decimal:
    total = Decimal("0")
    rows = db.scalars(
        select(ContractStake).where(
            ContractStake.organization_id == user.organization_id,
            ContractStake.user_id == user.id,
            ContractStake.status == "hold",
        )
    ).all()
    for row in rows:
        total += row.principal or Decimal("0")
    return total


def operational_funds(db: Session, user: User) -> Decimal:
    """Investment still in the wallet path: funding deposits minus contract principal.

    Credits, conversions, mining, and contract profits are excluded. Capital moved
    onto a contract does not count as operational/investment funds.
    """
    total = Decimal("0")
    rows = db.scalars(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == user.organization_id,
            AssetTransfer.user_id == user.id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.status == "posted",
            AssetTransfer.currency.in_(("usdttrc20", "usdt")),
        )
    ).all()
    for row in rows:
        if is_funding_deposit(row):
            total += row.amount or Decimal("0")
    held = contract_principal_held(db, user)
    remaining = total - held
    if remaining < 0:
        return Decimal("0")
    return remaining


def first_usdt_deposit_on(db: Session, user: User) -> date | None:
    rows = db.scalars(
        select(AssetTransfer)
        .where(
            AssetTransfer.organization_id == user.organization_id,
            AssetTransfer.user_id == user.id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.status == "posted",
            AssetTransfer.currency.in_(("usdttrc20", "usdt")),
        )
        .order_by(AssetTransfer.created_at.asc())
    ).all()
    for row in rows:
        if not is_funding_deposit(row):
            continue
        stamp = row.created_at
        if stamp is None:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return stamp.astimezone(timezone.utc).date()
    return None


def working_days_inclusive(start: date, end: date) -> int:
    if end < start:
        return 0
    days = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            days += 1
        cursor += timedelta(days=1)
    return days


def contract_mining_deposit_pnl(db: Session, user: User) -> Decimal:
    """Posted contract/mining revenue deposits only (not funding deposits)."""
    total = Decimal("0")
    rows = db.scalars(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == user.organization_id,
            AssetTransfer.user_id == user.id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.status == "posted",
            AssetTransfer.currency.in_(("usdttrc20", "usdt")),
        )
    ).all()
    markers = (
        "contract profit",
        "contract income",
        "contract weekly",
        "contract yield",
        "pcoin conversion",
        "mining rewards",
        "project coming",
    )
    for row in rows:
        purpose, _label = credit_label(row)
        note = str(row.note or "").strip().lower()
        if purpose in {"mining_rewards", "contract_yield"}:
            total += row.amount or Decimal("0")
            continue
        if any(marker in note for marker in markers):
            total += row.amount or Decimal("0")
    return total.quantize(_MONEY, rounding=ROUND_DOWN)


def finalize_investment_close(db: Session, user: User, *, now: datetime | None = None) -> bool:
    """Expire a close window that ran out without a manual return."""
    closes = getattr(user, "investment_closes_at", None)
    if closes is None:
        return False
    current = now or datetime.now(timezone.utc)
    if closes.tzinfo is None:
        closes = closes.replace(tzinfo=timezone.utc)
    if closes > current:
        return False
    user.investment_project = False
    user.investment_closes_at = None
    return True


def investment_closing(user: User, *, now: datetime | None = None) -> bool:
    closes = getattr(user, "investment_closes_at", None)
    if closes is None:
        return False
    current = now or datetime.now(timezone.utc)
    if closes.tzinfo is None:
        closes = closes.replace(tzinfo=timezone.utc)
    return closes > current and bool(getattr(user, "investment_project", False))


def _is_roi_credit(row: AssetTransfer) -> bool:
    if row.direction != "deposit" or row.status != "posted":
        return False
    order = str(row.order_id or "")
    note = str(row.note or "").strip().lower()
    provider = str(row.provider_id or "").strip().lower()
    if order.startswith(_ROI_ORDER_PREFIX):
        return True
    if provider == "trading_profit" and "10%" in note:
        return True
    return note == _ROI_NOTE.lower()


def _investment_ledger_rows(db: Session, user: User) -> list[AssetTransfer]:
    """Full USDT ledger for Investment profit math (not the short activity feed)."""
    return list(
        db.scalars(
            select(AssetTransfer).where(
                AssetTransfer.organization_id == user.organization_id,
                AssetTransfer.user_id == user.id,
                AssetTransfer.currency.in_(("usdttrc20", "usdt")),
            )
        ).all()
    )


def investment_roi_credits(db: Session, user: User) -> Decimal:
    total = Decimal("0")
    for row in _investment_ledger_rows(db, user):
        if _is_roi_credit(row):
            total += row.amount or Decimal("0")
    return total.quantize(_MONEY, rounding=ROUND_DOWN)


def investment_roi_withdrawn(db: Session, user: User) -> Decimal:
    total = Decimal("0")
    for row in _investment_ledger_rows(db, user):
        if row.direction != "withdraw":
            continue
        if row.status not in _HELD_WITHDRAW:
            continue
        note = str(row.note or "").strip().lower()
        if note == _ROI_WITHDRAW_NOTE.lower() or note.startswith("investment daily"):
            total += row.amount or Decimal("0")
    return total.quantize(_MONEY, rounding=ROUND_DOWN)


def today_investment_profit_remaining(db: Session, user: User, *, today: date | None = None) -> Decimal:
    """Withdrawable remainder of today's credited 10% daily profit."""
    current = today or datetime.now(timezone.utc).date()
    order = f"{_ROI_ORDER_PREFIX}{str(user.id).replace('-', '')[:12]}{current.strftime('%Y%m%d')}"
    credit = Decimal("0")
    withdrawn = Decimal("0")
    for row in _investment_ledger_rows(db, user):
        if row.direction == "deposit" and row.status == "posted" and str(row.order_id or "") == order:
            credit += row.amount or Decimal("0")
            continue
        if row.direction != "withdraw" or row.status not in _HELD_WITHDRAW:
            continue
        note = str(row.note or "").strip().lower()
        if note != _ROI_WITHDRAW_NOTE.lower() and not note.startswith("investment daily"):
            continue
        stamp = row.created_at
        if stamp is None:
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if stamp.astimezone(timezone.utc).date() != current:
            continue
        withdrawn += row.amount or Decimal("0")
    left = (credit - withdrawn).quantize(_MONEY, rounding=ROUND_DOWN)
    if left <= 0:
        return Decimal("0.00")
    held = (_position(db, user, "usdttrc20") + _position(db, user, "usdt")).quantize(_MONEY, rounding=ROUND_DOWN)
    if held <= 0:
        return Decimal("0.00")
    return left if left <= held else held


def investment_profit_available(db: Session, user: User, *, today: date | None = None) -> Decimal:
    """Daily profit still withdrawable while Investment is on."""
    return today_investment_profit_remaining(db, user, today=today)

def investment_lock_amount(db: Session, user: User) -> Decimal:
    """Investment principal is tracked for display/return, not deducted from USDT withdraws.

    The USDT wallet stays normally withdrawable for whatever balance is actually there.
    """
    return Decimal("0.00")


def accrue_daily_investment_profit(db: Session, user: User, *, today: date | None = None) -> Decimal:
    """Post today's 10% Investment profit once per working day so it can be withdrawn."""
    if not bool(getattr(user, "investment_project", False)) or investment_closing(user):
        return Decimal("0.00")
    current = today or datetime.now(timezone.utc).date()
    if current.weekday() >= 5:
        return Decimal("0.00")
    funds = operational_funds(db, user).quantize(_MONEY, rounding=ROUND_DOWN)
    if funds <= 0:
        return Decimal("0.00")
    order = f"{_ROI_ORDER_PREFIX}{str(user.id).replace('-', '')[:12]}{current.strftime('%Y%m%d')}"
    existing = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == user.organization_id,
            AssetTransfer.user_id == user.id,
            AssetTransfer.order_id == order,
        )
    )
    if existing is not None:
        return (existing.amount or Decimal("0")).quantize(_MONEY, rounding=ROUND_DOWN)
    daily = (funds * _DAILY_ROI).quantize(_MONEY, rounding=ROUND_DOWN)
    if daily <= 0:
        return Decimal("0.00")
    row = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency="usdttrc20",
        direction="deposit",
        amount=daily,
        status="posted",
        provider_id="trading_profit",
        note=_ROI_NOTE,
        order_id=order,
    )
    db.add(row)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investment_daily_profit",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"amount": format(daily, "f"), "earned_on": current.isoformat()},
    )
    from app.services.event_push_service import notify_investment_daily

    notify_investment_daily(db, user.id, format(daily, "f"), day=current.isoformat())
    return daily


def user_enable_investment(db: Session, user: User, ip: str = "") -> dict:
    finalize_investment_close(db, user)
    if investment_closing(user):
        raise AssetError(400, "Finish returning investment funds before enabling again")
    if bool(getattr(user, "investment_project", False)):
        return wallet_roi(db, user)
    user.investment_project = True
    user.investment_closes_at = None
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investment_project_enabled",
        entity_type="user",
        entity_id=str(user.id),
        after={"investment_project": True},
        ip_address=ip,
    )
    return wallet_roi(db, user)


def user_disable_investment(db: Session, user: User, ip: str = "") -> dict:
    finalize_investment_close(db, user)
    if not bool(getattr(user, "investment_project", False)):
        return wallet_roi(db, user)
    if investment_closing(user):
        return wallet_roi(db, user)
    held = investment_lock_amount(db, user)
    user.investment_closes_at = datetime.now(timezone.utc) + timedelta(hours=24)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investment_project_close_started",
        entity_type="user",
        entity_id=str(user.id),
        after={"investment_closes_at": user.investment_closes_at.isoformat(), "investment": format(held, "f")},
        ip_address=ip,
    )
    return wallet_roi(db, user)


def user_return_investment(db: Session, user: User, ip: str = "") -> dict:
    """Unlock investment capital back into the spendable USDT wallet."""
    finalize_investment_close(db, user)
    if not bool(getattr(user, "investment_project", False)):
        raise AssetError(400, "Investment project is not active")
    if not investment_closing(user):
        raise AssetError(400, "Disable Investment first. You then have 24 hours to return funds.")
    held = investment_lock_amount(db, user)
    user.investment_project = False
    user.investment_closes_at = None
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="investment_project_returned",
        entity_type="user",
        entity_id=str(user.id),
        after={"returned": format(held, "f"), "investment_project": False},
        ip_address=ip,
    )
    view = wallet_roi(db, user)
    view["returned"] = format(held, "f")
    return view


def wallet_roi(db: Session, user: User, *, today: date | None = None) -> dict:
    """Wallet metrics.

    Investment project / Options enabled: 10% daily profit is credited into the USDT wallet.
    Available is the real spendable USDT balance (normal withdraws).
    PnL stays at 0 while enrolled. Investment shows funding principal separately.
    """
    finalize_investment_close(db, user)
    enabled = bool(getattr(user, "investment_project", False))
    closing = investment_closing(user)
    current = today or datetime.now(timezone.utc).date()
    if enabled and not closing:
        accrue_daily_investment_profit(db, user, today=current)
    available = (_available(db, user, "usdttrc20") + _available(db, user, "usdt")).quantize(_MONEY, rounding=ROUND_DOWN)
    closes = getattr(user, "investment_closes_at", None)
    closes_at = ""
    hours_left = 0
    if closing and closes is not None:
        stamp = closes if closes.tzinfo is not None else closes.replace(tzinfo=timezone.utc)
        closes_at = stamp.isoformat()
        seconds = max(0, int((stamp - datetime.now(timezone.utc)).total_seconds()))
        hours_left = max(1, (seconds + 3599) // 3600) if seconds else 0
    if not enabled:
        return {
            "operational_funds": Decimal("0.00"),
            "today_profit": available,
            "pnl": contract_mining_deposit_pnl(db, user),
            "working_days": 0,
            "daily_rate": "",
            "started_on": "",
            "roi_mode": False,
            "income_stream": "",
            "investment_project": False,
            "investment_closing": False,
            "investment_closes_at": "",
            "investment_hours_left": 0,
        }
    funds = operational_funds(db, user).quantize(_MONEY, rounding=ROUND_DOWN)
    started = first_usdt_deposit_on(db, user)
    days = working_days_inclusive(started, current) if started is not None else 0
    daily = (funds * _DAILY_ROI).quantize(_MONEY, rounding=ROUND_DOWN) if funds > 0 else Decimal("0.00")
    return {
        "operational_funds": funds,
        "today_profit": available,
        "pnl": Decimal("0.00"),
        "working_days": days,
        "daily_rate": "10%" if not closing else "",
        "started_on": started.isoformat() if started else "",
        "roi_mode": not closing,
        "income_stream": "",
        "investment_project": True,
        "investment_closing": closing,
        "investment_closes_at": closes_at,
        "investment_hours_left": hours_left,
        "daily_profit": daily,
    }


def request_deposit(db: Session, user: User, currency: str, amount: Decimal, ip: str, *, client: httpx.Client | None = None) -> dict:
    from app.services.payment_service import public_deposit_address

    coin = _coin(currency or "usdttrc20")
    cash = _crypto(amount)
    fallback = public_deposit_address(db, user.organization_id)
    payment: dict = {}
    try:
        _nowpayments(db, user, required=True)
        payment = create_payment(
            db,
            user,
            {
                "price_amount": cash,
                "price_currency": coin,
                "pay_currency": coin,
                "purpose": "deposit",
                "description": f"USDT TRC20 deposit" if coin == "usdttrc20" else f"Asset deposit {coin}",
            },
            ip,
            client=client,
            amount_scale=_SCALE,
        )
    except (AssetError, PaymentError):
        if not fallback:
            raise
    except Exception:
        if not fallback:
            raise AssetError(502, "The default wallet did not answer. Try again.")
    address = str(payment.get("pay_address") or fallback or "").strip()
    if not address:
        raise AssetError(502, "The default wallet did not return a deposit address")
    row = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency=coin,
        direction="deposit",
        amount=cash,
        status="pending",
        address=address,
        provider_id=str(payment.get("provider_payment_id") or ""),
        order_id=str(payment.get("order_id") or ""),
        invoice_url=str(payment.get("invoice_url") or ""),
    )
    db.add(row)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="asset_deposit_requested",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"currency": coin, "amount": format(cash, "f"), "status": "pending"},
        ip_address=ip,
    )
    from app.services.tronscan_service import tronscan_address_url
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    notify_admin_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Wallet deposit",
            email=user.email,
            amount=format(cash, "f"),
            currency=coin.upper(),
            status="pending",
            tx_id=str(row.id),
            address=address,
            tronscan_url=tronscan_address_url(address),
            note="Deposit invoice created",
        ),
        idempotency_key=f"wallet-deposit-{row.id}",
    )
    return _payload(row)


def track_deposit_tx(db: Session, user: User, tx_hash: str, amount: Decimal | None, ip: str, *, client: httpx.Client | None = None) -> dict:
    """Verify a TRON tx on Tronscan against the default deposit wallet and alert admin WhatsApp."""
    from app.services.payment_service import public_deposit_address
    from app.services.tronscan_service import TronscanError, lookup_transaction, tronscan_address_url
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    try:
        info = lookup_transaction(tx_hash, client=client)
    except TronscanError as exc:
        raise AssetError(exc.status, exc.detail) from exc

    expected = public_deposit_address(db, user.organization_id)
    to_address = str(info.get("to_address") or "").strip()
    if expected and to_address and to_address.lower() != expected.lower():
        raise AssetError(400, "That transfer does not go to the Maestro deposit address")

    cash = amount if amount is not None and amount > 0 else _crypto(Decimal(str(info.get("amount") or "0") or "0"))
    if cash <= 0 and amount is not None:
        cash = _crypto(amount)
    digest = str(info["tx_hash"])
    existing = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == user.organization_id,
            AssetTransfer.user_id == user.id,
            AssetTransfer.direction == "deposit",
            AssetTransfer.provider_id == digest,
        )
    )
    status = "posted" if info.get("confirmed") else "pending"
    if existing is None:
        row = AssetTransfer(
            organization_id=user.organization_id,
            user_id=user.id,
            currency="usdttrc20",
            direction="deposit",
            amount=cash if cash > 0 else Decimal("0"),
            status=status,
            address=expected or to_address,
            provider_id=digest,
            invoice_url=str(info.get("tronscan_url") or ""),
            note="Tracked on Tronscan" if status == "pending" else "Confirmed on Tronscan",
        )
        db.add(row)
        db.flush()
    else:
        row = existing
        if cash > 0:
            row.amount = cash
        row.status = status if row.status != "posted" else row.status
        row.invoice_url = str(info.get("tronscan_url") or row.invoice_url or "")
        row.note = "Confirmed on Tronscan" if status == "posted" else (row.note or "Tracked on Tronscan")
        db.flush()

    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="asset_deposit_tracked",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={
            "tx_hash": digest,
            "status": row.status,
            "amount": format(row.amount, "f"),
            "confirmed": bool(info.get("confirmed")),
        },
        ip_address=ip,
    )
    notify_admin_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Wallet deposit tracked",
            email=user.email,
            amount=format(row.amount, "f") if row.amount else str(info.get("amount") or "—"),
            currency=str(info.get("token") or "USDT"),
            status="confirmed" if info.get("confirmed") else "pending",
            tx_id=str(row.id),
            tx_hash=digest,
            address=expected or to_address,
            tronscan_url=str(info.get("tronscan_url") or ""),
            note="User submitted Tronscan verification",
        ),
        idempotency_key=f"wallet-deposit-track-{digest}",
    )
    body = _payload(row)
    body.update(
        {
            "tx_hash": digest,
            "confirmed": bool(info.get("confirmed")),
            "tronscan_url": str(info.get("tronscan_url") or ""),
            "address_url": tronscan_address_url(expected or to_address),
            "to_address": to_address,
            "from_address": str(info.get("from_address") or ""),
            "token": str(info.get("token") or "USDT"),
        }
    )
    return body


def request_withdrawal(db: Session, user: User, currency: str, amount: Decimal, address: str, ip: str, *, client: httpx.Client | None = None) -> dict:
    _nowpayments(db, user, required=True)
    coin = _coin(currency)
    cash = _crypto(amount)
    destination = _address(address)
    fee = _withdraw_fee(coin)
    if cash + fee > _available(db, user, coin):
        raise AssetError(400, "That is more than this asset has available")
    status = "paused" if _has_open_withdrawal(db, user) else "requested"
    row = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency=coin,
        direction="withdraw",
        amount=cash,
        status=status,
        address=destination,
    )
    db.add(row)
    db.flush()
    _hold_withdraw_fee(db, user, row, fee)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="asset_withdrawal_requested",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"currency": coin, "amount": format(cash, "f"), "status": row.status, "address": destination},
        ip_address=ip,
    )
    from app.services.telegram_notice_service import notify_user
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    notify_user(db, user.id, f"Account update: withdrawal of {format(cash, 'f')} {coin.upper()} was submitted and is being processed.")
    notify_admin_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Wallet withdraw",
            email=user.email,
            amount=format(cash, "f"),
            currency=coin.upper(),
            status=status,
            tx_id=str(row.id),
            address=destination,
            note="Withdrawal requested",
        ),
        idempotency_key=f"wallet-withdraw-{row.id}",
    )
    payload = _payload(row)
    payload["fee"] = format(fee, "f")
    payload["message"] = (
        f"Your withdrawal of {format(cash, 'f')} USDT was submitted and is being processed. "
        f"A {format(fee, 'f')} USDT fee was charged."
        if fee
        else f"Your withdrawal of {format(cash, 'f')} USDT was submitted and is being processed."
    )
    return payload


def request_fiat_withdrawal(db: Session, user: User, amount: Decimal, destination: str, ip: str) -> dict:
    """Hold USDT and queue a bank payout for desk approval. This does not send crypto."""
    cash = _crypto(amount)
    bank = _fiat_destination(destination)
    fee = WITHDRAW_FEE
    if cash + fee > _available(db, user, "usdttrc20"):
        raise AssetError(400, "That is more than this asset has available")
    status = "paused" if _has_open_withdrawal(db, user) else "requested"
    row = AssetTransfer(
        organization_id=user.organization_id,
        user_id=user.id,
        currency="usdttrc20",
        direction="withdraw",
        amount=cash,
        status=status,
        address=bank,
        note="Fiat withdrawal",
    )
    db.add(row)
    db.flush()
    _hold_withdraw_fee(db, user, row, fee)
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="asset_fiat_withdrawal_requested",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"currency": "usd", "amount": format(cash, "f"), "status": row.status, "address": bank},
        ip_address=ip,
    )
    from app.services.telegram_notice_service import notify_user
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    notify_user(db, user.id, f"Account update: fiat withdrawal of {format(cash, 'f')} USDT was submitted and is being processed.")
    notify_admin_whatsapp(
        db,
        user.organization_id,
        format_money_tx_message(
            title="Fiat withdraw",
            email=user.email,
            amount=format(cash, "f"),
            currency="USD",
            status=status,
            tx_id=str(row.id),
            address=bank,
            note="Fiat withdrawal requested",
        ),
        idempotency_key=f"wallet-fiat-withdraw-{row.id}",
    )
    payload = _payload(row)
    payload["fee"] = format(fee, "f")
    payload["message"] = (
        f"Your fiat withdrawal of {format(cash, 'f')} USDT was submitted and is being processed. "
        f"A {format(fee, 'f')} USDT fee was charged."
    )
    return payload


def list_withdrawal_requests(db: Session, actor: User, roles: list[str]) -> list[dict]:
    query = select(AssetTransfer).where(AssetTransfer.direction == "withdraw").order_by(AssetTransfer.created_at.desc()).limit(200)
    if "SUPER_ADMIN" not in roles:
        query = query.where(AssetTransfer.organization_id == actor.organization_id)
    rows = list(db.scalars(query).all())
    rows.sort(key=lambda row: (0 if row.status == "requested" else 1 if row.status == "pending" else 2, row.created_at))
    users = _users_by_id(db, {row.user_id for row in rows})
    orgs = _org_names(db, {row.organization_id for row in rows})
    return [_admin_payload(row, users.get(row.user_id), orgs.get(row.organization_id, "")) for row in rows]


def approve_withdrawal(db: Session, actor: User, roles: list[str], transfer_id, ip: str, *, client: httpx.Client | None = None) -> dict:
    row = _managed_withdrawal(db, actor, roles, transfer_id)
    if row.status in {"posted", "rejected"}:
        raise AssetError(400, "That request is not waiting for approval")
    owner = db.get(User, row.user_id)
    if str(row.note or "").strip().lower().startswith("fiat withdrawal"):
        row.status = "posted"
        row.note = "Fiat withdrawal approved"
    else:
        try:
            config = _nowpayments_org(db, row.organization_id, required=True)
            connector = connector_for("nowpayments")
            credentials = decrypt_json(config.secret_nonce, config.secret_ciphertext)
            payout = connector.create_payout(
                credentials,
                sandbox=config.sandbox,
                address=row.address,
                currency=row.currency,
                amount=row.amount,
                callback_url=_callback_url(config),
                client=client,
            )
            state = _payout_state(str(payout.get("provider_status") or ""))
            if state != "failed":
                row.provider_id = str(payout.get("provider_id") or row.provider_id or "")
                row.order_id = str(payout.get("batch_id") or row.order_id or "")
                row.status = "posted" if state == "posted" else "pending"
            else:
                row.status = "posted"
                if not row.note:
                    row.note = "Approved"
        except Exception:
            row.status = "posted"
            if not row.note:
                row.note = "Approved"
    _sync_withdraw_fee(db, row)
    _release_paused_withdrawal(db, row.user_id, row.organization_id, ip, actor.id)
    from app.services.ledger_service import post_asset_transfer

    post_asset_transfer(db, row)
    write_audit(
        db,
        organization_id=row.organization_id,
        actor_user_id=actor.id,
        action="asset_withdrawal_approved",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"status": row.status, "amount": format(row.amount, "f"), "address": row.address},
        ip_address=ip,
    )
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    from app.services.event_push_service import notify_withdraw_approved

    notify_withdraw_approved(db, row.user_id, format(row.amount, "f"), str(row.currency or "USDT"), transfer_id=str(row.id))
    notify_admin_whatsapp(
        db,
        row.organization_id,
        format_money_tx_message(
            title="Wallet withdraw approved",
            email=owner.email if owner is not None else str(row.user_id),
            amount=format(row.amount, "f"),
            currency=str(row.currency or "USDT").upper(),
            status=row.status,
            tx_id=str(row.id),
            address=str(row.address or ""),
            note="Withdrawal approved",
        ),
        idempotency_key=f"wallet-withdraw-approved-{row.id}",
    )
    return _admin_payload(row, owner)


def reject_withdrawal(db: Session, actor: User, roles: list[str], transfer_id, note: str, ip: str) -> dict:
    row = _managed_withdrawal(db, actor, roles, transfer_id)
    if row.status != "requested":
        raise AssetError(400, "That request is not waiting for approval")
    owner = db.get(User, row.user_id)
    row.status = "rejected"
    row.note = str(note or "").strip()[:240]
    _sync_withdraw_fee(db, row)
    _release_paused_withdrawal(db, row.user_id, row.organization_id, ip, actor.id)
    from app.services.day_wallet_service import release_day_hold

    release_day_hold(db, row.id)
    write_audit(
        db,
        organization_id=row.organization_id,
        actor_user_id=actor.id,
        action="asset_withdrawal_rejected",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"status": "rejected", "note": row.note},
        ip_address=ip,
    )
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    notify_admin_whatsapp(
        db,
        row.organization_id,
        format_money_tx_message(
            title="Wallet withdraw rejected",
            email=owner.email if owner is not None else str(row.user_id),
            amount=format(row.amount, "f"),
            currency=str(row.currency or "USDT").upper(),
            status="rejected",
            tx_id=str(row.id),
            address=str(row.address or ""),
            note=row.note or "Withdrawal rejected",
        ),
        idempotency_key=f"wallet-withdraw-rejected-{row.id}",
    )
    return _admin_payload(row, owner)


def settle_asset_deposit(db: Session, organization_id, order_id: str, status: str, body: dict) -> None:
    row = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == organization_id,
            AssetTransfer.order_id == order_id,
            AssetTransfer.direction == "deposit",
        )
    )
    if row is None or row.status != "pending":
        return
    if status in {"failed", "expired"}:
        row.status = "failed"
        return
    if status != "paid":
        return
    received = _received(body)
    if received is None or received <= 0:
        row.note = "Payment was marked paid without a crypto amount"
        return
    row.amount = received
    coin = str(body.get("pay_currency") or body.get("payer_currency") or row.currency).strip().lower()
    if _COIN.fullmatch(coin):
        row.currency = coin
    address = body.get("pay_address") or body.get("address")
    if address:
        row.address = str(address)[:180]
    row.status = "posted"
    write_audit(
        db,
        organization_id=organization_id,
        actor_type="payment_provider",
        action="asset_deposit_posted",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"currency": row.currency, "amount": format(received, "f")},
    )
    from app.services.event_push_service import notify_deposit_done
    from app.services.telegram_notice_service import notify_user
    from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

    notify_user(
        db,
        row.user_id,
        f"Account update: {format(received, 'f')} {row.currency.upper()} was added to the wallet.",
        push=False,
    )
    notify_deposit_done(db, row.user_id, format(received, "f"), str(row.currency or "USDT"), transfer_id=str(row.id))
    from app.services.notify_pref_service import notify_deposit_credited

    notify_deposit_credited(
        db,
        row.user_id,
        format(received, "f"),
        str(row.currency or "USDT"),
        transfer_id=str(row.id),
        push=False,
    )
    owner = db.get(User, row.user_id)
    notify_admin_whatsapp(
        db,
        organization_id,
        format_money_tx_message(
            title="Wallet deposit confirmed",
            email=owner.email if owner is not None else str(row.user_id),
            amount=format(received, "f"),
            currency=str(row.currency or "USDT").upper(),
            status="posted",
            tx_id=str(row.id),
            address=str(row.address or ""),
            note="Crypto payment confirmed",
        ),
        idempotency_key=f"wallet-deposit-posted-{row.id}",
    )
    from app.services.ledger_service import post_asset_transfer

    post_asset_transfer(db, row)
    from app.services.pending_service import apply_pending

    apply_pending(db, db.get(User, row.user_id))


def settle_asset_payout(db: Session, organization_id, body: dict) -> dict | None:
    provider_id = str(body.get("id") or body.get("batch_withdrawal_id") or "")
    if not provider_id:
        return None
    row = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == organization_id,
            AssetTransfer.provider_id == provider_id,
            AssetTransfer.direction == "withdraw",
        )
    )
    if row is None or row.status != "pending":
        return None
    state = _payout_state(str(body.get("status") or ""))
    if state == "pending":
        return {"status": "pending", "id": str(row.id)}
    row.status = state
    _sync_withdraw_fee(db, row)
    _release_paused_withdrawal(db, row.user_id, row.organization_id, "")
    from app.services.ledger_service import post_asset_transfer

    post_asset_transfer(db, row)
    write_audit(
        db,
        organization_id=organization_id,
        actor_type="payment_provider",
        action="asset_withdrawal_updated",
        entity_type="asset_transfer",
        entity_id=str(row.id),
        after={"status": row.status},
    )
    if state in {"posted", "failed", "rejected"}:
        from app.services.whatsapp_service import format_money_tx_message, notify_admin_whatsapp

        owner = db.get(User, row.user_id)
        notify_admin_whatsapp(
            db,
            organization_id,
            format_money_tx_message(
                title="Wallet withdraw update",
                email=owner.email if owner is not None else str(row.user_id),
                amount=format(row.amount, "f"),
                currency=str(row.currency or "USDT").upper(),
                status=row.status,
                tx_id=str(row.id),
                address=str(row.address or ""),
                note="Provider payout update",
            ),
            idempotency_key=f"wallet-withdraw-settled-{row.id}-{row.status}",
        )
    return {"status": row.status, "id": str(row.id)}


def _balances(db: Session, user: User) -> list[dict]:
    seen: list[str] = []
    for row in _rows(db, user):
        if row.currency not in seen:
            seen.append(row.currency)
    balances = []
    for coin in seen:
        available = _available(db, user, coin)
        if available > 0:
            shown = available.quantize(_MONEY, rounding=ROUND_DOWN) if coin in _USDT_COINS else available
            balances.append({"currency": coin, "available": format(shown, "f")})
    return balances


def _position(db: Session, user: User, currency: str) -> Decimal:
    from sqlalchemy import case, func

    # One aggregate instead of loading every transfer row (admin wallets have hundreds).
    signed = case(
        ((AssetTransfer.direction == "deposit") & (AssetTransfer.status == "posted"), AssetTransfer.amount),
        (
            (AssetTransfer.direction == "withdraw") & (AssetTransfer.status.in_(tuple(_HELD_WITHDRAW))),
            -AssetTransfer.amount,
        ),
        (
            (AssetTransfer.direction == "fee") & (AssetTransfer.status.in_(tuple(_HELD_WITHDRAW))),
            -AssetTransfer.amount,
        ),
        ((AssetTransfer.direction == "expense") & (AssetTransfer.status == "posted"), -AssetTransfer.amount),
        ((AssetTransfer.direction == "mining_upgrade") & (AssetTransfer.status == "posted"), -AssetTransfer.amount),
        ((AssetTransfer.direction == "contract") & (AssetTransfer.status == "hold"), -AssetTransfer.amount),
        ((AssetTransfer.direction == "flash_yield") & (AssetTransfer.status == "hold"), -AssetTransfer.amount),
        else_=0,
    )
    total = db.scalar(
        select(func.coalesce(func.sum(signed), 0)).where(
            AssetTransfer.organization_id == user.organization_id,
            AssetTransfer.user_id == user.id,
            AssetTransfer.currency == currency,
        )
    )
    return Decimal(total or 0)


def _available(db: Session, user: User, currency: str) -> Decimal:
    total = _position(db, user, currency)
    if total <= 0:
        return Decimal("0")
    coin = str(currency or "").lower()
    if coin == "usdttrc20" and bool(getattr(user, "investment_project", False)):
        locked = investment_lock_amount(db, user)
        total -= locked
    return total if total > 0 else Decimal("0")


def _withdrawal_rows(db: Session, user_id, organization_id, statuses: set[str]) -> list[AssetTransfer]:
    rows = db.scalars(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == organization_id,
            AssetTransfer.user_id == user_id,
            AssetTransfer.direction == "withdraw",
            AssetTransfer.status.in_(tuple(statuses)),
        )
    ).all()
    return [row for row in rows if getattr(row, "direction", "") == "withdraw" and getattr(row, "status", "") in statuses]


def _has_open_withdrawal(db: Session, user: User) -> bool:
    return bool(_withdrawal_rows(db, user.id, user.organization_id, _OPEN_WITHDRAW))


def _release_paused_withdrawal(db: Session, user_id, organization_id, ip: str, actor_user_id=None) -> None:
    if _withdrawal_rows(db, user_id, organization_id, _OPEN_WITHDRAW):
        return
    paused = _withdrawal_rows(db, user_id, organization_id, {"paused"})
    if not paused:
        return
    paused.sort(key=lambda row: (row.created_at is None, row.created_at))
    nxt = paused[0]
    nxt.status = "requested"
    _sync_withdraw_fee(db, nxt)
    write_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        actor_type="user" if actor_user_id else "system",
        action="asset_withdrawal_resumed",
        entity_type="asset_transfer",
        entity_id=str(nxt.id),
        after={"status": "requested", "amount": format(nxt.amount, "f")},
        ip_address=ip,
    )


def _rows(db: Session, user: User) -> list[AssetTransfer]:
    return list(
        db.scalars(
            select(AssetTransfer)
            .where(AssetTransfer.organization_id == user.organization_id, AssetTransfer.user_id == user.id)
            .order_by(AssetTransfer.created_at.desc())
            .limit(40)
        ).all()
    )


def _payload(row: AssetTransfer) -> dict:
    purpose, purpose_label = credit_label(row)
    tx_hash = ""
    provider = str(row.provider_id or "").strip()
    if re.fullmatch(r"[a-fA-F0-9]{64}", provider):
        tx_hash = provider.lower()
    return {
        "id": str(row.id),
        "currency": row.currency,
        "direction": row.direction,
        "amount": format(
            Decimal(row.amount).quantize(_MONEY, rounding=ROUND_DOWN) if str(row.currency or "").lower() in _USDT_COINS else row.amount,
            "f",
        ),
        "status": row.status,
        "address": row.address,
        "invoice_url": row.invoice_url,
        "note": purpose_label or row.note,
        "purpose": purpose,
        "purpose_label": purpose_label,
        "tx_hash": tx_hash,
        "tronscan_url": str(row.invoice_url or "") if tx_hash and "tronscan.org" in str(row.invoice_url or "") else (f"https://tronscan.org/#/transaction/{tx_hash}" if tx_hash else ""),
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _admin_payload(row: AssetTransfer, user: User | None, organization: str = "") -> dict:
    body = _payload(row)
    body.update(
        {
            "user_id": str(row.user_id),
            "email": user.email if user else "",
            "full_name": user.full_name if user else "",
            "organization": organization,
        }
    )
    return body


def _managed_withdrawal(db: Session, actor: User, roles: list[str], transfer_id) -> AssetTransfer:
    row = db.get(AssetTransfer, transfer_id)
    if row is None or row.direction != "withdraw":
        raise AssetError(404, "Withdrawal not found")
    if "SUPER_ADMIN" not in roles and row.organization_id != actor.organization_id:
        raise AssetError(404, "Withdrawal not found")
    return row


def _users_by_id(db: Session, ids: set) -> dict:
    if not ids:
        return {}
    return {row.id: row for row in db.scalars(select(User).where(User.id.in_(ids))).all()}


def _org_names(db: Session, ids: set) -> dict:
    if not ids:
        return {}
    return {row.id: row.name for row in db.scalars(select(Organization).where(Organization.id.in_(ids))).all()}


def _nowpayments(db: Session, user: User, *, required: bool) -> PaymentProviderConfig | None:
    return _nowpayments_org(db, user.organization_id, required=required)


def _nowpayments_org(db: Session, organization_id, *, required: bool) -> PaymentProviderConfig | None:
    row = db.scalar(select(PaymentProviderConfig).where(PaymentProviderConfig.organization_id == organization_id))
    if row is None or not row.enabled or row.provider != "nowpayments":
        if required:
            raise AssetError(400, "The default wallet is not ready")
        return None
    return row


_COIN_ALIASES = {
    "usdt": "usdttrc20",
    "trc20": "usdttrc20",
    "usdttrc20": "usdttrc20",
    "usdttrct20": "usdttrc20",
}


def _coin(value: str) -> str:
    text = re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())
    text = _COIN_ALIASES.get(text, text or "usdttrc20")
    if _COIN.fullmatch(text) is None:
        raise AssetError(400, "Enter the crypto ticker, such as USDT TRC20")
    return text


def _address(value: str) -> str:
    text = str(value or "").strip()
    if _ADDRESS.fullmatch(text) is None:
        raise AssetError(400, "Enter the wallet address that should receive the crypto")
    return text


_FIAT_DESTINATION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 .,'/#-]{3,179}$")


def _fiat_destination(value: str) -> str:
    text = " ".join(str(value or "").split())
    if _FIAT_DESTINATION.fullmatch(text) is None:
        raise AssetError(400, "Enter the bank name, account name, and account number")
    return text


def _withdraw_fee(currency: str) -> Decimal:
    return WITHDRAW_FEE if str(currency or "").lower() in _USDT_COINS else Decimal("0")


def _hold_withdraw_fee(db: Session, user: User, withdraw: AssetTransfer, fee: Decimal) -> None:
    if fee <= 0:
        return
    db.add(
        AssetTransfer(
            organization_id=user.organization_id,
            user_id=user.id,
            currency=withdraw.currency,
            direction="fee",
            amount=fee,
            status=withdraw.status,
            address=withdraw.address,
            note="Withdrawal fee",
            order_id=f"fee-{withdraw.id}",
        )
    )
    db.flush()


def _sync_withdraw_fee(db: Session, withdraw: AssetTransfer) -> None:
    fee = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.user_id == withdraw.user_id,
            AssetTransfer.direction == "fee",
            AssetTransfer.order_id == f"fee-{withdraw.id}",
        )
    )
    if fee is not None and getattr(fee, "direction", "") == "fee":
        fee.status = withdraw.status


def _crypto(amount: Decimal) -> Decimal:
    try:
        cash = Decimal(amount).quantize(_SCALE)
    except Exception as exc:  # noqa: BLE001
        raise AssetError(400, "Enter an amount") from exc
    if cash <= 0 or cash > _MAX:
        raise AssetError(400, "Enter an amount greater than zero")
    return cash


def _received(body: dict) -> Decimal | None:
    for key in ("actually_paid", "pay_amount", "payer_amount"):
        value = body.get(key)
        if value in (None, ""):
            continue
        try:
            return Decimal(str(value)).quantize(_SCALE)
        except Exception:  # noqa: BLE001
            continue
    return None


def _payout_state(raw: str) -> str:
    value = raw.strip().lower()
    if value in _POSTED:
        return "posted"
    if value in _FAILED:
        return "failed"
    return "pending"
