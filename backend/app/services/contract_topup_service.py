"""Direct contract top-ups.

A payment for today is approved only after the default wallet address has
received it. A back-dated top-up is recorded as already approved and is not
checked against that address.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, ROUND_DOWN
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.connectors.payments import canonical_status, connector_for
from app.core.encryption import decrypt_json
from app.domain.audit import write_audit
from app.models.chain_entities import ContractStake, ContractTopup
from app.models.entities import AssetTransfer, User
from app.services.account_service import get_visible_account
from app.services.asset_service import AssetError, _nowpayments_org, request_deposit, settle_asset_deposit
from app.services.contract_service import ContractServiceError, fund_contract

_SCALE = Decimal("0.00000001")


def ensure_topup_table(db: Session) -> None:
    ContractTopup.__table__.create(bind=db.get_bind(), checkfirst=True)


def list_topups(db: Session, user: User) -> list[dict]:
    ensure_topup_table(db)
    rows = db.scalars(
        select(ContractTopup)
        .where(ContractTopup.organization_id == user.organization_id, ContractTopup.user_id == user.id)
        .order_by(ContractTopup.created_at.desc())
        .limit(20)
    ).all()
    return [_payload(row) for row in rows]


def start_topup(db: Session, user: User, roles: list[str], account_id: UUID, amount: Decimal, earned_on, ip: str) -> dict:
    ensure_topup_table(db)
    cash = Decimal(amount).quantize(_SCALE, rounding=ROUND_DOWN)
    if cash <= 0:
        raise ContractServiceError(400, "Enter an amount")
    account = get_visible_account(db, user, roles, account_id)
    if account.connection_method != "blockchain":
        raise ContractServiceError(400, "Choose a blockchain contract account")
    today = datetime.now(timezone.utc).date()
    backdated = earned_on is not None and earned_on < today
    row = ContractTopup(
        organization_id=user.organization_id,
        user_id=user.id,
        account_id=account.id,
        amount=cash,
        earned_on=earned_on,
        status="approved" if backdated else "waiting",
    )
    db.add(row)
    db.flush()
    if backdated:
        _record_backdated(db, user, account, cash, earned_on, ip)
        return {**_payload(row), "verified": False}
    try:
        deposit = request_deposit(db, user, "usdttrc20", cash, ip)
    except AssetError as exc:
        raise ContractServiceError(exc.status, exc.detail) from exc
    transfer = db.get(AssetTransfer, deposit["id"])
    row.order_id = transfer.order_id if transfer is not None else ""
    row.provider_payment_id = transfer.provider_id if transfer is not None else ""
    row.address = str(deposit.get("address") or "")
    db.flush()
    return {**_payload(row), "invoice_url": deposit.get("invoice_url") or "", "verified": False}


def verify_topup(db: Session, user: User, roles: list[str], topup_id: UUID, ip: str) -> dict:
    ensure_topup_table(db)
    row = db.get(ContractTopup, topup_id)
    if row is None or row.user_id != user.id or row.organization_id != user.organization_id:
        raise ContractServiceError(404, "That contract top-up was not found")
    today = datetime.now(timezone.utc).date()
    if row.earned_on is not None and row.earned_on < today:
        return {**_payload(row), "verified": False, "detail": "Back-dated top-ups are not checked against the wallet"}
    if row.status == "approved":
        return {**_payload(row), "verified": True}
    paid = _default_wallet_received(db, row)
    if not paid:
        return {**_payload(row), "verified": False, "detail": "The default wallet has not received this payment yet"}
    fund_contract(db, user, roles, row.account_id, row.amount, ip)
    row.status = "approved"
    db.flush()
    return {**_payload(row), "verified": True, "detail": "The default wallet received the payment and the contract was funded"}


def _default_wallet_received(db: Session, row: ContractTopup) -> bool:
    transfer = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == row.organization_id,
            AssetTransfer.user_id == row.user_id,
            AssetTransfer.order_id == row.order_id,
            AssetTransfer.direction == "deposit",
        )
    )
    if transfer is not None and transfer.status == "posted":
        return True
    config = _nowpayments_org(db, row.organization_id, required=False)
    connector = connector_for(config.provider) if config is not None else None
    if config is None or connector is None or not hasattr(connector, "fetch_payment") or not row.provider_payment_id:
        return False
    credentials = decrypt_json(config.secret_nonce, config.secret_ciphertext)
    fetched = connector.fetch_payment(credentials, sandbox=config.sandbox, provider_payment_id=row.provider_payment_id)
    status = canonical_status(config.provider, str(fetched.get("provider_status") or ""))
    if status != "paid":
        return False
    received = fetched.get("pay_amount") or row.amount
    settle_asset_deposit(
        db,
        row.organization_id,
        row.order_id,
        status,
        {"pay_currency": "usdttrc20", "actually_paid": str(received), "pay_address": fetched.get("pay_address") or row.address},
    )
    transfer = db.scalar(
        select(AssetTransfer).where(
            AssetTransfer.organization_id == row.organization_id,
            AssetTransfer.order_id == row.order_id,
            AssetTransfer.direction == "deposit",
        )
    )
    return transfer is not None and transfer.status == "posted"


def _record_backdated(db: Session, user: User, account, cash: Decimal, earned_on, ip: str) -> None:
    stake = ContractStake(
        organization_id=user.organization_id,
        user_id=user.id,
        account_id=account.id,
        principal=cash,
        yield_earned=Decimal("0"),
        status="hold",
        last_yield_on=earned_on,
    )
    db.add(stake)
    db.flush()
    write_audit(
        db,
        organization_id=user.organization_id,
        actor_user_id=user.id,
        action="contract_topup_backdated",
        entity_type="contract_stake",
        entity_id=str(stake.id),
        after={"amount": format(cash, "f"), "earned_on": earned_on.isoformat(), "verified": False},
        ip_address=ip,
    )


def _payload(row: ContractTopup) -> dict:
    return {
        "id": str(row.id),
        "account_id": str(row.account_id),
        "amount": format(row.amount, "f"),
        "earned_on": row.earned_on.isoformat() if row.earned_on else "",
        "address": row.address,
        "status": row.status,
        "backdated": bool(row.earned_on and row.earned_on < row.created_at.date()) if row.created_at else False,
    }
