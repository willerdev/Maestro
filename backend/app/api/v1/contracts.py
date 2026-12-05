from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_db, get_principal
from app.api.v1.router import _client_ip
from app.blockchain.contract_service import (
    list_indexed,
    overview,
    prepare_deposit,
    prepare_withdraw,
    status_payload,
    user_on_chain,
    verify_transaction,
)
from app.blockchain.web3_client import BlockchainError
from app.core.rate_limit import WindowLimiter
from app.services.account_service import AccountError
from app.services.contract_service import ContractServiceError, cancel_contract, desk, fund_contract, withdraw_contract
from app.blockchain.contract_service import legacy_disabled

router = APIRouter()
_limiter = WindowLimiter()


class FundIn(BaseModel):
    account_id: UUID
    amount: Decimal


class PrepareIn(BaseModel):
    wallet_address: str = Field(min_length=42, max_length=42)
    amount: Decimal


class VerifyIn(BaseModel):
    tx_hash: str = Field(min_length=66, max_length=66)


def _run(func):
    try:
        return func()
    except (ContractServiceError, AccountError, BlockchainError) as exc:
        raise HTTPException(status_code=exc.status, detail=exc.detail) from exc


@router.get("/contracts")
@router.get("/contracts/overview")
def contracts_overview(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = _run(lambda: overview(db))
    db.commit()
    return body


@router.get("/contracts/status")
def contracts_status(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = _run(status_payload)
    db.commit()
    return body


@router.get("/contracts/transactions")
def contracts_transactions(
    event_type: str | None = None,
    wallet: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(get_principal),
    db: Session = Depends(get_db),
):
    principal.require("accounts.read")
    rows = list_indexed(db, event_type=event_type, wallet=wallet, limit=limit)
    db.commit()
    return {"transactions": rows}


@router.get("/contracts/deposits")
def contracts_deposits(limit: int = Query(default=100, ge=1, le=500), principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    rows = list_indexed(db, event_type="Deposit", limit=limit)
    db.commit()
    return {"deposits": rows}


@router.get("/contracts/withdrawals")
def contracts_withdrawals(limit: int = Query(default=100, ge=1, le=500), principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    rows = list_indexed(db, event_type="Withdrawal", limit=limit)
    db.commit()
    return {"withdrawals": rows}


@router.get("/contracts/balance/{wallet_address}")
def contracts_balance(wallet_address: str, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = _run(lambda: user_on_chain(wallet_address))
    db.commit()
    return body


@router.get("/contracts/user/{user_id}")
def contracts_user(user_id: UUID, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    from app.models.entities import Account, AccountGrant
    from sqlalchemy import select

    if str(user_id) != str(principal.user.id):
        principal.require("users.manage")
    grants = db.scalars(select(AccountGrant.account_id).where(AccountGrant.user_id == user_id)).all()
    accounts = db.scalars(select(Account).where(Account.id.in_(list(grants)), Account.connection_method == "blockchain")).all() if grants else []
    wallets = [row.account_number for row in accounts if row.account_number]
    on_chain = []
    for wallet in wallets:
        try:
            on_chain.append(user_on_chain(wallet))
        except BlockchainError:
            continue
    txs = []
    for wallet in wallets:
        txs.extend(list_indexed(db, wallet=wallet, limit=50))
    db.commit()
    return {"user_id": str(user_id), "wallets": on_chain, "transactions": txs}


@router.post("/contracts/deposit/prepare")
def contracts_deposit_prepare(payload: PrepareIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    if _limiter.hit(f"vault-prep:{principal.user.id}", limit=20, window_seconds=60):
        raise HTTPException(429, "Too many prepare requests")
    body = _run(lambda: prepare_deposit(payload.wallet_address, payload.amount))
    db.commit()
    return body


@router.post("/contracts/withdraw/prepare")
def contracts_withdraw_prepare(payload: PrepareIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    if _limiter.hit(f"vault-prep:{principal.user.id}", limit=20, window_seconds=60):
        raise HTTPException(429, "Too many prepare requests")
    body = _run(lambda: prepare_withdraw(payload.wallet_address, payload.amount))
    db.commit()
    return body


@router.post("/contracts/transactions/verify")
def contracts_verify(payload: VerifyIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    body = _run(lambda: verify_transaction(db, payload.tx_hash))
    db.commit()
    return body


@router.post("/contracts/sync")
def contracts_sync(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    from app.blockchain.balance_sync import sync_vault

    body = _run(lambda: sync_vault(db))
    db.commit()
    return body


@router.get("/contracts/desk")
def contract_desk(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = desk(db, principal.user, principal.roles)
    try:
        body["vault"] = overview(db)
    except BlockchainError as exc:
        body["vault"] = {"configured": False, "detail": exc.detail}
    db.commit()
    return body


@router.post("/contracts/fund")
def post_fund(payload: FundIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    if legacy_disabled():
        raise HTTPException(
            409,
            "Legacy ledger funding is disabled. Use /api/v1/contracts/deposit/prepare and deposit on-chain to the vault.",
        )
    if _limiter.hit(f"contract:{principal.user.id}", limit=10, window_seconds=60):
        raise HTTPException(429, "Too many contract transfers")
    body = _run(lambda: fund_contract(db, principal.user, principal.roles, payload.account_id, payload.amount, _client_ip(request)))
    db.commit()
    return body


@router.post("/contracts/{stake_id}/cancel")
def post_cancel(stake_id: UUID, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    if legacy_disabled():
        raise HTTPException(409, "Legacy contract cancel is disabled. Use on-chain vault withdraw.")
    body = _run(lambda: cancel_contract(db, principal.user, principal.roles, stake_id, _client_ip(request)))
    db.commit()
    return body


@router.post("/contracts/{stake_id}/withdraw")
def post_withdraw(stake_id: UUID, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    if legacy_disabled():
        raise HTTPException(409, "Legacy contract withdraw is disabled. Use /api/v1/contracts/withdraw/prepare.")
    body = _run(lambda: withdraw_contract(db, principal.user, principal.roles, stake_id, _client_ip(request)))
    db.commit()
    return body
