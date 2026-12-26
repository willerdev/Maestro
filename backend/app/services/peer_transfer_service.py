"""Private member-to-member transfers of mining or Investor assets.

The recipient is named by email. Lists never include a user directory, full
email, name, or wallet address. Assets stay reserved for one hour, and the
recipient can watch that hour as incoming progress.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_DOWN
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.chain.money import format_amount, parse_amount
from app.domain.audit import write_audit
from app.models.entities import InvestorDesk, PeerAssetTransfer, User
from app.services.user_notice_log import record_user_notice

DELAY = timedelta(hours=1)
_MONEY = Decimal("0.01")
_OPEN = "pending"
_DONE = "completed"


class PeerTransferError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        self.status = status
        self.detail = detail


def ensure_tables(db: Session) -> None:
    PeerAssetTransfer.__table__.create(bind=db.get_bind(), checkfirst=True)


def mask_email(email: str) -> str:
    local, _, domain = str(email or "").strip().lower().partition("@")
    if not domain:
        return "Member"
    head = local[:1] if local else "*"
    return f"{head}***@{domain}"


def mining_peer_delta(db: Session, org_id, user_id) -> int:
    """Completed coins received, minus coins reserved or already sent."""
    ensure_tables(db)
    incoming = db.scalar(
        select(func.coalesce(func.sum(PeerAssetTransfer.amount_atomic), 0)).where(
            PeerAssetTransfer.organization_id == org_id,
            PeerAssetTransfer.recipient_user_id == user_id,
            PeerAssetTransfer.kind == "mining",
            PeerAssetTransfer.status == _DONE,
        )
    )
    outgoing = db.scalar(
        select(func.coalesce(func.sum(PeerAssetTransfer.amount_atomic), 0)).where(
            PeerAssetTransfer.organization_id == org_id,
            PeerAssetTransfer.sender_user_id == user_id,
            PeerAssetTransfer.kind == "mining",
            PeerAssetTransfer.status.in_((_OPEN, _DONE)),
        )
    )
    return int(incoming or 0) - int(outgoing or 0)


def investor_peer_delta(db: Session, user_id) -> Decimal:
    """Completed Investor assets received, minus assets reserved or already sent."""
    ensure_tables(db)
    incoming = db.scalar(
        select(func.coalesce(func.sum(PeerAssetTransfer.amount), 0)).where(
            PeerAssetTransfer.recipient_user_id == user_id,
            PeerAssetTransfer.kind == "investor",
            PeerAssetTransfer.status == _DONE,
        )
    )
    outgoing = db.scalar(
        select(func.coalesce(func.sum(PeerAssetTransfer.amount), 0)).where(
            PeerAssetTransfer.sender_user_id == user_id,
            PeerAssetTransfer.kind == "investor",
            PeerAssetTransfer.status.in_((_OPEN, _DONE)),
        )
    )
    return (Decimal(incoming or 0) - Decimal(outgoing or 0)).quantize(_MONEY, rounding=ROUND_DOWN)


def overview(db: Session, user: User) -> dict:
    ensure_tables(db)
    settle_due(db, user_id=user.id)
    rows = db.scalars(
        select(PeerAssetTransfer)
        .where(
            PeerAssetTransfer.organization_id == user.organization_id,
            or_(PeerAssetTransfer.sender_user_id == user.id, PeerAssetTransfer.recipient_user_id == user.id),
        )
        .order_by(PeerAssetTransfer.created_at.desc())
        .limit(40)
    ).all()
    outgoing = []
    incoming = []
    for row in rows:
        item = _payload(db, row, user.id)
        if row.sender_user_id == user.id:
            outgoing.append(item)
        else:
            incoming.append(item)
    return {
        "delay_seconds": int(DELAY.total_seconds()),
        "mining_available": _mining_available_text(db, user),
        "investor_available": format(_investor_available(db, user), "f"),
        "outgoing": outgoing,
        "incoming": incoming,
    }


def start_transfer(db: Session, user: User, *, kind: str, amount: str, email: str) -> dict:
    ensure_tables(db)
    settle_due(db, user_id=user.id)
    kind = str(kind or "").strip().lower()
    if kind not in {"mining", "investor"}:
        raise PeerTransferError(400, "Choose mining or Investor assets")
    recipient = _recipient(db, user, email)
    now = datetime.now(timezone.utc)
    if kind == "mining":
        atomic = _mining_amount(amount)
        if atomic > _mining_available_atomic(db, user):
            raise PeerTransferError(400, "That is more than the mining balance")
        cash = Decimal(format_amount(atomic))
    else:
        cash = _investor_amount(amount)
        atomic = 0
        if cash > _investor_available(db, user):
            raise PeerTransferError(400, "That is more than the Investor balance")
        desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == recipient.id))
        if desk is None or desk.consented_at is None:
            raise PeerTransferError(400, "That account cannot receive this transfer")
    row = PeerAssetTransfer(
        organization_id=user.organization_id,
        sender_user_id=user.id,
        recipient_user_id=recipient.id,
        kind=kind,
        amount=cash,
        amount_atomic=atomic,
        status=_OPEN,
        created_at=now,
        available_at=now + DELAY,
    )
    db.add(row)
    db.flush()
    unit = "PCoin" if kind == "mining" else "USDT"
    label = "mining" if kind == "mining" else "Investor"
    incoming = f"{format(cash, 'f')} {unit} of {label} assets is on the way. It arrives after 1 hour."
    record_user_notice(
        db,
        recipient.id,
        channel="in_app",
        title="Incoming assets",
        body=incoming,
        status="delivered",
    )
    _push(db, user.id, "Transfer started", f"{format(cash, 'f')} {unit} of {label} assets is reserved and arrives after 1 hour.", item_key=f"transfer-started:{row.id}")
    _push(db, recipient.id, "Incoming assets", incoming, item_key=f"transfer-incoming:{row.id}")
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="peer_transfer_started",
        entity_type="peer_asset_transfer",
        entity_id=str(row.id),
        after={"kind": kind, "amount": format(cash, "f"), "status": _OPEN},
    )
    return _payload(db, row, user.id)


def cancel_transfer(db: Session, user: User, transfer_id: UUID) -> dict:
    ensure_tables(db)
    row = db.scalar(select(PeerAssetTransfer).where(PeerAssetTransfer.id == transfer_id).with_for_update())
    if row is None or row.organization_id != user.organization_id or row.sender_user_id != user.id:
        raise PeerTransferError(404, "Transfer not found")
    if row.status != _OPEN:
        raise PeerTransferError(409, "That transfer can no longer be cancelled")
    row.status = "cancelled"
    row.cancelled_at = datetime.now(timezone.utc)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="peer_transfer_cancelled",
        entity_type="peer_asset_transfer",
        entity_id=str(row.id),
        after={"kind": row.kind, "status": "cancelled"},
    )
    return _payload(db, row, user.id)


def settle_due(db: Session, *, user_id=None) -> int:
    ensure_tables(db)
    now = datetime.now(timezone.utc)
    query = select(PeerAssetTransfer).where(PeerAssetTransfer.status == _OPEN, PeerAssetTransfer.available_at <= now)
    if user_id is not None:
        query = query.where(or_(PeerAssetTransfer.sender_user_id == user_id, PeerAssetTransfer.recipient_user_id == user_id))
    rows = db.scalars(query.with_for_update()).all()
    settled = 0
    for row in rows:
        if _complete(db, row, now):
            settled += 1
    if settled:
        db.flush()
    return settled


def _complete(db: Session, row: PeerAssetTransfer, now: datetime) -> bool:
    sender = db.get(User, row.sender_user_id)
    recipient = db.get(User, row.recipient_user_id)
    if sender is None or recipient is None or not recipient.is_active:
        row.status = "failed"
        return False
    if row.kind == "mining":
        if _mining_available_atomic(db, sender) + int(row.amount_atomic or 0) < int(row.amount_atomic or 0):
            row.status = "failed"
            return False
        _ensure_coin_wallet(db, recipient)
    else:
        desk = db.scalar(select(InvestorDesk).where(InvestorDesk.user_id == recipient.id))
        if desk is None or desk.consented_at is None:
            row.status = "failed"
            return False
        if _investor_available(db, sender) + Decimal(row.amount or 0) < Decimal(row.amount or 0):
            row.status = "failed"
            return False
        if desk.funded_at is None:
            desk.funded_at = now
        if desk.status in {"", "draft", "none", "consent"}:
            desk.status = "funded"
    row.status = _DONE
    row.completed_at = now
    unit = "PCoin" if row.kind == "mining" else "USDT"
    arrived = f"{format(Decimal(row.amount), 'f')} {unit} arrived."
    record_user_notice(
        db,
        recipient.id,
        channel="in_app",
        title="Assets received",
        body=arrived,
        status="delivered",
    )
    _push(db, row.sender_user_id, "Transfer completed", f"{format(Decimal(row.amount), 'f')} {unit} was delivered.", item_key=f"transfer-completed:{row.id}")
    _push(db, recipient.id, "Assets received", arrived, item_key=f"transfer-received:{row.id}")
    write_audit(
        db,
        organization_id=row.organization_id,
        actor_user_id=row.sender_user_id,
        actor_type="system",
        action="peer_transfer_completed",
        entity_type="peer_asset_transfer",
        entity_id=str(row.id),
        after={"kind": row.kind, "amount": format(Decimal(row.amount), "f"), "status": _DONE},
    )
    return True


def _push(db: Session, user_id, title: str, body: str, *, item_key: str = "") -> None:
    from app.services.fcm_service import push_user_notice

    try:
        push_user_notice(db, user_id, title, body, item_key=item_key)
    except Exception:
        pass


def _recipient(db: Session, sender: User, email: str) -> User:
    normalized = str(email or "").strip().lower()
    if "@" not in normalized or normalized == sender.email:
        raise PeerTransferError(400, "Enter the email of the person who should receive these assets")
    recipient = db.scalar(select(User).where(User.email == normalized))
    if (
        recipient is None
        or recipient.organization_id != sender.organization_id
        or not recipient.is_active
        or recipient.id == sender.id
    ):
        raise PeerTransferError(400, "That account cannot receive this transfer")
    return recipient


def _mining_amount(raw: str) -> int:
    try:
        return parse_amount(raw)
    except ValueError as exc:
        raise PeerTransferError(400, str(exc)) from exc


def _investor_amount(raw: str) -> Decimal:
    try:
        cash = Decimal(str(raw).strip())
    except Exception as exc:  # noqa: BLE001
        raise PeerTransferError(400, "Enter a valid amount") from exc
    if cash <= 0:
        raise PeerTransferError(400, "Amount must be greater than zero")
    if cash > Decimal("1000000000"):
        raise PeerTransferError(400, "Enter a smaller amount")
    return cash.quantize(_MONEY, rounding=ROUND_DOWN)


def _mining_available_atomic(db: Session, user: User) -> int:
    from app.services.conversion_service import _spendable

    return max(0, _spendable(db, user.organization_id, user.id))


def _mining_available_text(db: Session, user: User) -> str:
    return format_amount(_mining_available_atomic(db, user))


def _investor_available(db: Session, user: User) -> Decimal:
    from app.services.investor_desk_service import _desk, _settled_balance, ensure_tables as ensure_investor

    ensure_investor(db)
    desk = _desk(db, user)
    if desk is None or desk.consented_at is None:
        return Decimal("0")
    value = _settled_balance(db, desk)
    return value if value > 0 else Decimal("0")


def _ensure_coin_wallet(db: Session, user: User) -> None:
    from app.chain.crypto import new_keypair
    from app.core.encryption import encrypt_json
    from app.models.chain_entities import ChainWallet

    existing = db.scalar(select(ChainWallet.id).where(ChainWallet.organization_id == user.organization_id, ChainWallet.user_id == user.id))
    if existing is not None:
        return
    private, public, address = new_keypair()
    nonce, ciphertext = encrypt_json({"private_key": private})
    db.add(
        ChainWallet(
            organization_id=user.organization_id,
            user_id=user.id,
            address=address,
            public_key=public,
            key_nonce=nonce,
            key_ciphertext=ciphertext,
        )
    )
    db.flush()


def _payload(db: Session, row: PeerAssetTransfer, viewer_id) -> dict:
    outgoing = row.sender_user_id == viewer_id
    other_id = row.recipient_user_id if outgoing else row.sender_user_id
    other = db.get(User, other_id)
    now = datetime.now(timezone.utc)
    created = _aware(row.created_at) or now
    available = _aware(row.available_at) or created
    span = max(1.0, (available - created).total_seconds())
    if row.status == _DONE:
        progress = 1.0
        remaining = 0
    elif row.status != _OPEN:
        progress = 0.0
        remaining = 0
    else:
        elapsed = max(0.0, (now - created).total_seconds())
        progress = min(1.0, elapsed / span)
        remaining = max(0, int((available - now).total_seconds()))
    unit = "PCOIN" if row.kind == "mining" else "USDT"
    amount = format_amount(int(row.amount_atomic)) if row.kind == "mining" else format(Decimal(row.amount).quantize(_MONEY), "f")
    return {
        "id": str(row.id),
        "kind": row.kind,
        "amount": amount,
        "unit": unit,
        "status": row.status,
        "direction": "out" if outgoing else "in",
        "counterpart": mask_email(other.email if other is not None else ""),
        "created_at": created.isoformat(),
        "available_at": available.isoformat(),
        "completed_at": _aware(row.completed_at).isoformat() if row.completed_at else "",
        "seconds_remaining": remaining,
        "progress": round(progress, 4),
        "can_cancel": outgoing and row.status == _OPEN,
    }


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
