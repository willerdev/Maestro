from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.api.v1.router import _client_ip
from app.core.database import get_db
from app.domain.rbac import allows
from app.services.asset_service import AssetError, asset_home, request_deposit, request_fiat_withdrawal, request_withdrawal, track_deposit_tx

router = APIRouter()


class DepositIn(BaseModel):
    currency: str = "usdttrc20"
    amount: Decimal


class DepositTrackIn(BaseModel):
    tx_hash: str
    amount: Decimal | None = None


class WithdrawIn(BaseModel):
    currency: str = "usdttrc20"
    amount: Decimal
    address: str
    earned_on: str = ""
    method: str = "usdt"
    pin: str = ""


def _allow(principal: Principal) -> None:
    if allows(principal.roles, "payments.manage") or allows(principal.roles, "portal.investor"):
        return
    raise HTTPException(403, "Assets are available to the desk owner and approved investors")


def _fail(exc: AssetError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.get("/assets")
def get_assets(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    return asset_home(db, principal.user)


@router.post("/assets/deposits")
def post_deposit(payload: DepositIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _allow(principal)
    try:
        row = request_deposit(db, principal.user, payload.currency, payload.amount, _client_ip(request))
        db.commit()
    except AssetError as exc:
        db.rollback()
        _fail(exc)
    return row


@router.post("/assets/deposits/track")
def post_deposit_track(payload: DepositTrackIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    _allow(principal)
    try:
        row = track_deposit_tx(db, principal.user, payload.tx_hash, payload.amount, _client_ip(request))
        db.commit()
    except AssetError as exc:
        db.rollback()
        _fail(exc)
    return row


@router.post("/assets/withdrawals")
def post_withdrawal(payload: WithdrawIn, request: Request, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    from datetime import date

    from app.services.day_wallet_service import prepare_dated_withdrawal

    _allow(principal)
    from app.services.auth_service import AuthError
    from app.services.pin_service import verify_transaction_pin

    try:
        verify_transaction_pin(
            db,
            principal.user,
            pin=payload.pin,
            device_id=request.headers.get("x-device-id", ""),
        )
    except AuthError as exc:
        db.commit()
        raise HTTPException(exc.status, exc.detail) from exc
    earned_on = None
    if str(payload.earned_on or "").strip():
        try:
            earned_on = date.fromisoformat(str(payload.earned_on).strip())
        except ValueError as exc:
            raise HTTPException(400, "Choose a valid day") from exc
    method = str(payload.method or "usdt").strip().lower()
    try:
        if method == "fiat":
            row = request_fiat_withdrawal(db, principal.user, payload.amount, payload.address, _client_ip(request))
        elif earned_on is None:
            row = request_withdrawal(db, principal.user, payload.currency, payload.amount, payload.address, _client_ip(request))
        else:
            row = prepare_dated_withdrawal(db, principal.user, payload.amount, payload.address, _client_ip(request), earned_on)
        db.commit()
    except AssetError as exc:
        db.rollback()
        _fail(exc)
    return row
