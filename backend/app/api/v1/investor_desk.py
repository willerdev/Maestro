from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_principal
from app.core.database import get_db
from app.services.investor_desk_service import (
    InvestorDeskError,
    confirm_link,
    consent,
    link_account,
    list_enrollments,
    mark_manual_account,
    mark_processing,
    overview,
    quote_withdrawal,
    request_withdrawal,
    fund_from_wallet,
    set_funded_amount,
    settle_withdrawal,
    start_signup,
)

router = APIRouter()


class ConsentIn(BaseModel):
    accepted: bool = False
    market_mode: str = "real"


class LinkIn(BaseModel):
    account_id: UUID


class ConfirmIn(BaseModel):
    user_id: UUID
    broker_ref: str = ""
    synthetic_confirmed: bool = False


class ManualAccountIn(BaseModel):
    broker_ref: str = ""


class FundedIn(BaseModel):
    amount: Decimal


class WithdrawIn(BaseModel):
    amount: Decimal


class SettleIn(BaseModel):
    settlement_ref: str = ""
    failed: bool = False


def _fail(exc: InvestorDeskError) -> None:
    raise HTTPException(exc.status, exc.detail) from exc


@router.get("/investor-desk/enrollments")
def get_enrollments(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    body = list_enrollments(db, principal.user)
    db.commit()
    return {"enrollments": body}


@router.post("/investor-desk/enrollments/{user_id}/account")
def post_manual_account(user_id: UUID, payload: ManualAccountIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    try:
        body = mark_manual_account(db, principal.user, user_id, payload.broker_ref)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.get("/investor-desk")
def get_investor_desk(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    body = overview(db, principal.user, principal.roles)
    db.commit()
    return body


@router.post("/investor-desk/consent")
def post_consent(payload: ConsentIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    try:
        body = consent(db, principal.user, accepted=payload.accepted, market_mode=payload.market_mode)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/investor-desk/signup")
def post_signup(principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.read")
    try:
        body = start_signup(db, principal.user)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/investor-desk/link")
def post_link(payload: LinkIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = link_account(db, principal.user, principal.roles, payload.account_id)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    except Exception as exc:
        db.rollback()
        status = getattr(exc, "status", 400)
        detail = getattr(exc, "detail", "Account could not be linked")
        raise HTTPException(status, detail) from exc
    return body


@router.post("/investor-desk/confirm")
def post_confirm(payload: ConfirmIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("users.manage")
    try:
        body = confirm_link(db, principal.user, payload.user_id, payload.broker_ref, synthetic_confirmed=payload.synthetic_confirmed)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/investor-desk/fund")
def post_fund(payload: FundedIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = fund_from_wallet(db, principal.user, payload.amount)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/investor-desk/funded")
def post_funded(payload: FundedIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = set_funded_amount(db, principal.user, payload.amount)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.get("/investor-desk/withdrawals/quote")
def get_quote(amount: Decimal, principal: Principal = Depends(get_principal)):
    principal.require("accounts.read")
    return quote_withdrawal(amount)


@router.post("/investor-desk/withdrawals")
def post_withdrawal(payload: WithdrawIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("accounts.write")
    try:
        body = request_withdrawal(db, principal.user, payload.amount)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/investor-desk/withdrawals/{withdrawal_id}/processing")
def post_processing(withdrawal_id: UUID, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("funds.manage")
    try:
        body = mark_processing(db, principal.user, withdrawal_id)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body


@router.post("/investor-desk/withdrawals/{withdrawal_id}/settle")
def post_settle(withdrawal_id: UUID, payload: SettleIn, principal: Principal = Depends(get_principal), db: Session = Depends(get_db)):
    principal.require("funds.manage")
    try:
        body = settle_withdrawal(db, principal.user, withdrawal_id, payload.settlement_ref, failed=payload.failed)
        db.commit()
    except InvestorDeskError as exc:
        db.rollback()
        _fail(exc)
    return body
